# Installing Jellyfin in a container

A short practice page for you to tamper with. The real docs are at
https://github.com/jellyfin/jellyfin.org/tree/master/docs

## Image

The official container image is `docker.io/jellyfin/jellyfin:latest`.

## Network

The web interface listens on port 8096.

## Storage

- `/config` holds the settings and database. Keep it on permanent storage.
- `/cache` holds temporary files.
- `/media` holds your films and music.

## Monitoring

Jellyfin exposes the `/health` endpoint. It answers with status 200 when the
server is healthy.
