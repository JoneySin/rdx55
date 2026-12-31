use axum::body::Bytes;
use grammers_client::{
    Client, InvocationError, SenderPool, media::Downloadable, session::storages::MemorySession, tl,
};
use serde::Deserialize;
use std::{
    collections::VecDeque,
    io,
    sync::Arc,
    time::{Duration, Instant},
};
use tokio::sync::{Mutex, OnceCell, Semaphore};
use tokio::time::{sleep, timeout};

#[derive(Deserialize, Clone, PartialEq, Eq)]
pub struct Document {
    pub id: i64,
    pub hash: i64,
    pub reference: Vec<u8>,
    pub dc: i32,
    pub size: u64,
}

impl Downloadable for Document {
    fn to_raw_input_location(&self) -> Option<tl::enums::InputFileLocation> {
        Some(
            tl::types::InputDocumentFileLocation {
                id: self.id,
                access_hash: self.hash,
                file_reference: self.reference.clone(),
                thumb_size: String::new(),
            }
            .into(),
        )
    }
    fn size(&self) -> Option<usize> {
        self.size.try_into().ok()
    }
    fn dc_id(&self) -> Option<i32> {
        Some(self.dc)
    }
}

#[derive(Clone, PartialEq, Eq)]
pub struct Block {
    pub doc: Arc<Document>,
    pub offset: u64,
    pub length: u32,
}

type Entry = (Block, Instant, Arc<OnceCell<Bytes>>);

pub struct Telegram {
    client: Client,
    permits: Semaphore,
    cache: Mutex<VecDeque<Entry>>,
    resume: Mutex<Instant>,
}

fn err() -> io::Error {
    io::Error::other("Telegram media read failed")
}

impl Telegram {
    pub async fn connect(
        token: String,
        hash: String,
        id: i32,
        concurrency: usize,
    ) -> io::Result<Self> {
        let SenderPool { runner, handle, .. } =
            SenderPool::new(Arc::new(MemorySession::default()), id);
        let client = Client::new(handle);
        tokio::spawn(runner.run());
        client.bot_sign_in(&token, &hash).await.map_err(|_| err())?;
        Ok(Self {
            client,
            permits: Semaphore::new(concurrency),
            cache: Mutex::new(VecDeque::new()),
            resume: Mutex::new(Instant::now()),
        })
    }

    async fn read(&self, block: &Block) -> io::Result<Bytes> {
        let index = i32::try_from(block.offset / u64::from(block.length)).map_err(|_| err())?;
        let expected = (block.doc.size - block.offset).min(block.length as u64) as usize;
        for attempt in 0..3 {
            let permit = self.permits.acquire().await.map_err(|_| err())?;
            loop {
                let wait = self
                    .resume
                    .lock()
                    .await
                    .saturating_duration_since(Instant::now());
                if wait.is_zero() {
                    break;
                }
                sleep(wait).await;
            }
            // grammers exports authorization to the media DC on demand.
            let mut download = self
                .client
                .iter_download(block.doc.as_ref())
                .chunk_size(block.length as i32)
                .skip_chunks(index);
            let response = timeout(Duration::from_secs(15), download.next()).await;
            drop(permit);
            match response {
                Ok(Ok(Some(data))) if data.len() == expected => return Ok(data.into()),
                Ok(Err(InvocationError::Rpc(rpc))) if rpc.code == 420 => {
                    let seconds = rpc.value.unwrap_or(5) as u64;
                    let mut resume = self.resume.lock().await;
                    *resume =
                        (*resume).max(Instant::now() + Duration::from_secs(seconds.min(86400) + 1));
                    if seconds > 15 {
                        return Err(err());
                    }
                }
                Ok(Err(InvocationError::Rpc(rpc))) if rpc.code < 500 => return Err(err()),
                _ => sleep(Duration::from_millis(200 * (attempt + 1))).await,
            }
        }
        Err(err())
    }

    pub async fn fetch(&self, block: Block) -> io::Result<Bytes> {
        let cell = {
            let mut cache = self.cache.lock().await;
            cache.retain(|(_, created, _)| created.elapsed() < Duration::from_secs(15));
            if let Some((_, _, entry)) = cache.iter().find(|(key, ..)| key == &block) {
                entry.clone()
            } else {
                let cell = Arc::new(OnceCell::new());
                if cache.len() >= 16 {
                    cache.pop_front();
                }
                cache.push_back((block.clone(), Instant::now(), cell.clone()));
                cell
            }
        };
        // A cancelled producer releases the cell for another waiting player.
        cell.get_or_try_init(|| self.read(&block)).await.cloned()
    }
}
