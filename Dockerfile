FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml README.md ./
COPY src ./src

RUN uv sync --no-dev

EXPOSE 8090

CMD ["uv", "run", "toy-lb", "serve", "--host", "0.0.0.0", "--port", "8090"]
