// jsdom outside-only skips the versioned bundles served by the app.
const assert = require('node:assert/strict');
module.exports = async function loadSharedAssets(document) {
  for (const node of document.querySelectorAll('script[src^="/assets/library-"],link[href^="/assets/library-"]')) {
    const response = await fetch(node.src || node.href);
    assert.equal(response.status, 200);
    const local = document.createElement(node.src ? 'script' : 'style');
    local.textContent = await response.text();
    node.replaceWith(local);
  }
};
