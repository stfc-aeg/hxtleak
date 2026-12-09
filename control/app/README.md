# HEXITEC leak detector web app

React web app for the hxtleak odin-control adapter, built with [Vite](https://vite.dev) and the
[odin-react](https://github.com/stfc-aeg/odin-react) component library (`@dssg/odin-react`).

## Development

Install the dependencies:

```
npm install
```

Run the development server, pointing it at a running hxtleak odin-control server. That server must
have CORS enabled (`enable_cors = true`), because the development server runs on a different port:

```
VITE_ENDPOINT_URL=http://<host>:8888 npm run dev
```

Then open http://localhost:3000.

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
