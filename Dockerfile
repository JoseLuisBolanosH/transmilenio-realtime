FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

# Run as a normal user, not root
RUN useradd --create-home tm && mkdir -p /data && chown tm /data
USER tm

ENTRYPOINT ["tm-producer"]
CMD ["live"]
