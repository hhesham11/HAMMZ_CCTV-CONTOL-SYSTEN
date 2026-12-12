# Campus AI frontend: build the React/Vite app, then serve the static files with nginx on port 5175.
FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm install --no-audit --no-fund
COPY . .
# The browser (on your Mac) calls the backend through the published port, so localhost works.
ARG VITE_API_URL=http://127.0.0.1:8001
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 5175
