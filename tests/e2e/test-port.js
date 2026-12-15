// Match the loopback address used by the local account fixture.
const { createServer } = require("node:net");
const { once } = require("node:events");
module.exports = async function testPort(exclude) {
  for (;;) {
    const s = createServer().listen(0, "127.0.0.1");
    await once(s, "listening");
    const { port } = s.address();
    await new Promise(resolve => s.close(resolve));
    if (port !== exclude) return port;
  }
};
