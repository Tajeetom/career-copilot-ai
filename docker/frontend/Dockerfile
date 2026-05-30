FROM node:20-alpine

WORKDIR /app

# Install dependencies
COPY frontend/package.json frontend/package-lock.json* /app/frontend/
WORKDIR /app/frontend
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

# Copy source
COPY frontend /app/frontend

# Build
RUN npm run build

# Serve static build (simple production)
# Use a lightweight node server to serve built assets
WORKDIR /app
RUN npm init -y && npm install -S serve
COPY frontend/dist ./dist

EXPOSE 3000
CMD ["npx", "serve", "-s", "dist", "-l", "3000"]
