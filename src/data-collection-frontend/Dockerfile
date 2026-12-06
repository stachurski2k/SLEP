# Build Stage
FROM node:20-alpine as build

WORKDIR /app

# Copy package files first for better caching
COPY package.json package-lock.json ./

# Install dependencies
RUN npm ci

# Copy the rest of the application
COPY . .

# Build arguments
ARG API_BASE_URL

# Set environment variables from build args so Vite can pick them up
ENV API_BASE_URL=$API_BASE_URL

# Build the application
RUN npm run build

# Production Stage
FROM nginx:alpine

# Copy built assets from build stage
COPY --from=build /app/dist /usr/share/nginx/html

# Self-signed certyfikat dla HTTPS (kamera wymaga bezpiecznego kontekstu)
RUN apk add --no-cache openssl \
    && mkdir -p /etc/nginx/certs \
    && openssl req -x509 -nodes -newkey rsa:2048 -days 3650 \
        -subj "/CN=slep-data-collection" \
        -keyout /etc/nginx/certs/key.pem -out /etc/nginx/certs/cert.pem

# Copy custom nginx config
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80 443

# Start Nginx
CMD ["nginx", "-g", "daemon off;"]