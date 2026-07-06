FROM python:3.11-slim

WORKDIR /app

# Install git and git-lfs
RUN apt-get update && apt-get install -y git git-lfs curl && \
    git lfs install && \
    rm -rf /var/lib/apt/lists/*

# Install actionlint
RUN curl -sL https://github.com/rhysd/actionlint/releases/latest/download/actionlint_linux_amd64.tar.gz | tar xz && \
    mv actionlint /usr/local/bin/

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENTRYPOINT ["python", "-m", "migration_toolkit"]
CMD ["run", "--config", "config.yaml"]
