// jsdom outside-only skips the versioned bundles served by the app.
const assert = require('node:assert/strict');
module.exports = async function loadSharedAssets(document) {
  for (const node of document.querySelectorAll('script[src^="/assets/library-"],link[href^="/assets/library-"]')) {
    const response = await fetch(node.src || node.href);
    assert.equal(response.status, 200);
    const local = document.createElement(node.src ? 'script' : 'style');
    local.textContent = await response.text();
    node.replaceWith(local);
    // jsdom orders dynamically inserted styles by insertion time. Restore document order.
    if (!node.src) {
      for (const style of document.querySelectorAll('style')) style.textContent=style.textContent;
    }
  }
};
