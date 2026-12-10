// The dev server passes /api to the backend: the api container in compose, or a local uvicorn.
module.exports = {
  '/api': {
    target: process.env.API_URL || 'http://localhost:8000',
    secure: false,
    changeOrigin: true,
  },
};
