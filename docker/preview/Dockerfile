FROM node@sha256:a9d1a8d55c021ed343f07bf360b214da01a663c00e1ea1ab925e64b296611a31 AS node
FROM python@sha256:aa943ce411423c7582288f18707ff66eddcbaeb510502d747a72aeb34f30d159
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
WORKDIR /opt/buildsphere
COPY docker/preview/package.json docker/preview/package-lock.json ./
COPY docker/preview/requirements.txt ./
RUN npm ci --ignore-scripts --no-audit --no-fund \
    && node node_modules/playwright/cli.js install --with-deps chromium \
    && pip install --no-cache-dir --require-hashes -r requirements.txt \
    && chmod -R a+rX /root/.cache/ms-playwright \
    && mv /root/.cache/ms-playwright /opt/browsers
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
COPY docker/preview/browser.cjs /opt/buildsphere/browser.cjs
COPY docker/preview/testing.cjs /opt/buildsphere/testing.cjs
USER 65534:65534
