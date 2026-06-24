# HITMAN-MD Downloader API

A fast media downloader API powered by yt-dlp, hosted on Render.

## Endpoints

All endpoints require header: `x-api-key: hitman-md-secret-2024`

| Endpoint | Params | Description |
|---|---|---|
| GET /api/ytmp3 | url or q | YouTube to MP3 |
| GET /api/ytmp4 | url or q, quality | YouTube to MP4 |
| GET /api/instagram | url | Instagram video/image |
| GET /api/tiktok | url | TikTok video |
| GET /api/facebook | url | Facebook video |
| GET /api/twitter | url | Twitter/X video |
| GET /api/spotify | q or url | Spotify/song search to MP3 |
| GET /api/anime | title, season, episode | Anime episode |
| GET /api/info | url | Media metadata |

## Deploy to Render

1. Push to GitHub
2. Connect repo on render.com
3. Set env var: HITMAN_API_KEY=hitman-md-secret-2024
4. Deploy!

## Example

```
GET https://hitman-md-api.onrender.com/api/ytmp3?url=https://youtube.com/watch?v=xxx
Headers: x-api-key: hitman-md-secret-2024
```
