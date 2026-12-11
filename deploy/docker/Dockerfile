# Container image for the hosted connector (see README.md in this folder).
# The server is standard-library Python; the image adds only the PDF reading packages, so the
# connector can read scanned pages and render page images. No compilers or extra tools are added.
FROM python:3.13-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    NHZBA_HOSTED=1 NHZBA_DATA_DIR=/data NHZBA_BIND=0.0.0.0 NHZBA_PORT=8789 \
    NHZBA_READING_PYTHON=/usr/local/bin/python
RUN pip install --no-cache-dir pypdfium2==5.15.2 pillow==13.0.0 pypdf==7.3.1 \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin nhzba \
    && mkdir /data && chown nhzba /data
WORKDIR /app
COPY server ./server
COPY tools/pdf_text.py tools/render_page.py tools/pdf_links.py ./tools/
COPY scripts/hosted_refresh.py ./scripts/
USER nhzba
EXPOSE 8789
CMD ["python", "server/http_server.py"]
