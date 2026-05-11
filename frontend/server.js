import http from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import path from 'node:path'

const distDir = path.resolve('./dist')
const port = Number.parseInt(process.env.PORT || '80', 10)
const backendBaseUrl = new URL(process.env.BACKEND_URL || 'http://backend:8000')

const mimeTypes = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2'
}

function sendJson(res, statusCode, payload) {
  res.writeHead(statusCode, { 'Content-Type': 'application/json; charset=utf-8' })
  res.end(JSON.stringify(payload))
}

async function serveFile(filePath, res) {
  const ext = path.extname(filePath).toLowerCase()
  const contentType = mimeTypes[ext] || 'application/octet-stream'
  const content = await readFile(filePath)
  res.writeHead(200, {
    'Content-Type': contentType,
    'Cache-Control': ext === '.html' ? 'no-cache' : 'public, max-age=31536000, immutable'
  })
  res.end(content)
}

async function proxyRequest(req, res) {
  const targetUrl = new URL(req.url || '/', backendBaseUrl)
  console.log(`代理请求 ${req.method} ${targetUrl.pathname}${targetUrl.search} -> ${backendBaseUrl.origin}`)
  const headers = { ...req.headers }
  headers.host = backendBaseUrl.host
  delete headers['content-length']

  const proxy = http.request(
    {
      protocol: backendBaseUrl.protocol,
      hostname: backendBaseUrl.hostname,
      port: backendBaseUrl.port || 80,
      method: req.method,
      path: targetUrl.pathname + targetUrl.search,
      headers
    },
    (backendRes) => {
      console.log(`代理响应 ${backendRes.statusCode} ${targetUrl.pathname}`)
      res.writeHead(backendRes.statusCode || 500, backendRes.headers)
      backendRes.pipe(res)
    }
  )

  proxy.on('error', (error) => {
    sendJson(res, 502, { message: '后端服务不可用', detail: error.message })
  })

  req.pipe(proxy)
}

const server = http.createServer(async (req, res) => {
  try {
    const requestUrl = new URL(req.url || '/', `http://${req.headers.host || 'localhost'}`)
    let pathname = decodeURIComponent(requestUrl.pathname)
    if (pathname.startsWith('/api/')) {
      await proxyRequest(req, res)
      return
    }
    if (pathname === '/') pathname = '/index.html'

    const filePath = path.join(distDir, pathname)
    try {
      const fileStat = await stat(filePath)
      if (fileStat.isDirectory()) {
        await serveFile(path.join(filePath, 'index.html'), res)
        return
      }
      await serveFile(filePath, res)
      return
    } catch {
      await serveFile(path.join(distDir, 'index.html'), res)
    }
  } catch (error) {
    sendJson(res, 500, { message: '前端服务错误', detail: error.message })
  }
})

server.listen(port, '0.0.0.0', () => {
  console.log(`前端服务已启动，监听端口 ${port}`)
})
