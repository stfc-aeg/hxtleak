# HEXITEC leak detector web app

React web app for the hxtleak odin-control adapter, built with [Vite](https://vite.dev) and the
[odin-react](https://github.com/stfc-aeg/odin-react) component library (`@dssg/odin-react`).

## Development

Install the dependencies:

```
npm install
```

Run the development server, then open http://localhost:3000:

```
npm run dev
```

The development server forwards API requests (`/api/...`) to the hxtleak odin-control server at
http://localhost:8888, so no CORS setup is needed. To use a server elsewhere, set `HXTLEAK_URL`:

```
HXTLEAK_URL=http://<host>:<port> npm run dev
```

Alternatively, `VITE_ENDPOINT_URL=http://<host>:<port>` makes the app send requests to that server
directly, which must then have CORS enabled (`enable_cors = true`).

To test the app end to end without the leak detector hardware, run the adapter in emulation mode
(`odin_control --config test/config/hxtleak_emulate.cfg` in `control`). The emulated conditions are
set through the adapter's `emulator` parameters: see "Emulation mode" in the top-level README.

## Testing

```
npm test
```

## Building

```
npm run build
```

This type-checks the app and builds it into `build/app`, which odin-control serves as its static
path. The `release_app` GitHub workflow runs this on each tag and attaches the result to the
release as `app_build.tgz`, which the Ansible deployment installs.

When the app is served by odin-control itself, `VITE_ENDPOINT_URL` is empty (see
`.env.production`), and API requests go to the same server that serves the app.
