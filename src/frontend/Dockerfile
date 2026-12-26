FROM node:22-bookworm-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392 AS build
WORKDIR /app/src/frontend
COPY src/frontend/package*.json ./
RUN npm ci
COPY src/frontend/index.html ./
COPY src/frontend/src ./src
COPY tests/frontend /app/tests/frontend
ARG APP_REVISION=unknown
ENV VITE_APP_REVISION=$APP_REVISION
ARG UI_HOME=projects
ENV VITE_HOME_PAGE=$UI_HOME
ARG PREVIEW_FRAME_ANCESTOR=
ENV VITE_PREVIEW_FRAME_ANCESTOR=$PREVIEW_FRAME_ANCESTOR
RUN npm test && npm run build
FROM nginx:stable-alpine@sha256:0985e772fb9f729e6fa0980da05fca5d9c468e870eed43071545afa9d2e27d94
COPY src/frontend/nginx.conf /etc/nginx/conf.d/default.conf
ARG APP_REVISION=unknown
LABEL org.opencontainers.image.revision=$APP_REVISION
COPY --from=build /app/src/frontend/dist /usr/share/nginx/html
RUN printf '%s\n' "$APP_REVISION" > /usr/share/nginx/html/revision.txt
