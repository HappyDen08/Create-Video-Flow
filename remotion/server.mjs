import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
import { BundlerInternals } from '@remotion/bundler';
import { openBrowser, renderMedia, renderStill, selectComposition } from '@remotion/renderer';

const PORT = 3000;
const VIDEOS = '/data/videos';
const MAX_BODY = 2_000_000;
// the browser that draws the frames reads the voiceover from this server
const MEDIA = `http://127.0.0.1:${PORT}/media`;
const TYPES = { '.m4a': 'audio/mp4', '.mp3': 'audio/mpeg', '.wav': 'audio/wav' };
const SCALES = [0.5, 1];

// the compositions, bundled when the image is built
const BUNDLE = path.resolve('build');

const inside = (root, relative) => {
  const resolved = path.resolve(root, relative);
  return resolved.startsWith(root + path.sep) ? resolved : null;
};

const send = (res, status, body) => {
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(JSON.stringify(body));
};

async function media(req, res) {
  const file = inside(VIDEOS, decodeURIComponent(new URL(req.url, MEDIA).pathname.slice('/media/'.length)));
  const type = file && TYPES[path.extname(file).toLowerCase()];
  const info = type && (await stat(file).catch(() => null));
  if (!info?.isFile()) return send(res, 404, { detail: 'not found' });
  // the page that draws the frames is served from another port
  res.writeHead(200, { 'content-type': type, 'content-length': info.size, 'access-control-allow-origin': '*' });
  createReadStream(file).pipe(res);
}

async function readJson(req) {
  let raw = '';
  for await (const chunk of req) {
    raw += chunk;
    if (raw.length > MAX_BODY) throw Object.assign(new Error('request is too large'), { status: 413 });
  }
  return JSON.parse(raw);
}

const target = (output, ext) => {
  const file = typeof output === 'string' && inside(VIDEOS, output);
  if (!file || !file.endsWith(ext)) throw Object.assign(new Error(`output must be a ${ext} file in ${VIDEOS}`), { status: 422 });
  return file;
};

// the animation Claude wrote, TSX to the CommonJS the compositions load; it runs in the page that draws the frames
async function withProgram({ code, ...props }) {
  if (typeof code !== 'string') throw Object.assign(new Error('code must be a string'), { status: 422 });
  try {
    const { code: program } = await BundlerInternals.esbuild.transform(code, { loader: 'tsx', format: 'cjs', target: 'es2022' });
    return { ...props, program, media: MEDIA };
  } catch (error) {
    throw Object.assign(new Error(`the code does not compile: ${error.message}`), { status: 422 });
  }
}

// draws the given frames, so a broken animation is found before the long render
async function check(req, res) {
  const { props, frames } = await readJson(req);
  const inputProps = await withProgram(props);
  const composition = await selectComposition({ serveUrl: BUNDLE, id: 'Short', inputProps });
  const browser = await openBrowser('chrome');
  try {
    for (const frame of frames) {
      try {
        await renderStill({ composition, serveUrl: BUNDLE, frame, inputProps, puppeteerInstance: browser, imageFormat: 'jpeg' });
      } catch (error) {
        throw Object.assign(new Error(`frame ${frame}: ${error.message}`), { status: 422 });
      }
    }
  } finally {
    await browser.close({ silent: true });
  }
  send(res, 200, {});
}

async function render(req, res) {
  const { props, output, scale } = await readJson(req);
  const outputLocation = target(output, '.mp4');
  if (!SCALES.includes(scale)) return send(res, 422, { detail: `scale must be one of ${SCALES}` });
  const inputProps = await withProgram(props);
  const composition = await selectComposition({ serveUrl: BUNDLE, id: 'Short', inputProps });
  // one tab: the server shares its memory with the Reels bot
  await renderMedia({
    composition, serveUrl: BUNDLE, codec: 'h264', audioCodec: 'aac', outputLocation, inputProps, scale,
    concurrency: 1, jpegQuality: 90,
  });
  send(res, 200, { frames: composition.durationInFrames });
}

async function still(req, res) {
  const { props, output } = await readJson(req);
  const outputLocation = target(output, '.jpg');
  const inputProps = await withProgram(props);
  const composition = await selectComposition({ serveUrl: BUNDLE, id: 'Thumbnail', inputProps });
  await renderStill({ composition, serveUrl: BUNDLE, output: outputLocation, inputProps, imageFormat: 'jpeg', jpegQuality: 92 });
  send(res, 200, {});
}

http.createServer((req, res) => {
  const route = req.method === 'GET' && req.url.startsWith('/media/') ? media
    : req.method === 'POST' && req.url === '/render' ? render
      : req.method === 'POST' && req.url === '/still' ? still
        : req.method === 'POST' && req.url === '/check' ? check : null;
  if (!route) return send(res, 404, { detail: 'not found' });
  // the animation runs in a page on this machine; a browser sends a JSON POST across origins only after a
  // CORS preflight this server never answers, so that page cannot start renders of its own
  if (req.method === 'POST' && req.headers['content-type'] !== 'application/json') {
    return send(res, 415, { detail: 'content-type must be application/json' });
  }
  route(req, res).catch((error) => {
    console.error(error);
    if (!res.headersSent) send(res, error.status ?? 500, { detail: String(error?.message ?? error).slice(0, 1000) });
  });
}).listen(PORT);
