FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

RUN pip install --no-cache-dir --only-binary=:all: aiohttp==3.14.5

COPY server.py /app/
COPY www /app/www/

# with-contenv reicht SUPERVISOR_TOKEN an den Server durch.
CMD ["/command/with-contenv", "python3", "/app/server.py"]
