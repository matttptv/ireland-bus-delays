FROM python:3.13-slim
WORKDIR /app
RUN useradd --create-home app
COPY pyproject.toml ./
COPY src ./src
COPY sql ./sql
RUN pip install --no-cache-dir -e ".[api]"
USER app
CMD ["python", "-m", "busdelays.collector"]
