FROM python:3.12-slim
WORKDIR /app
COPY collector.py server.py index.html ./
USER 65532:65532
ENTRYPOINT ["python","-B","-u","server.py"]
