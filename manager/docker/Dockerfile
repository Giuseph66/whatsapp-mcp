FROM golang:1.27-bookworm AS bridge-build
WORKDIR /src/whatsapp-bridge
COPY whatsapp-bridge/go.mod whatsapp-bridge/go.sum ./
RUN go mod download
COPY whatsapp-bridge/ ./
RUN CGO_ENABLED=1 go build -o /out/whatsapp-bridge .

FROM debian:bookworm AS whisper-build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git cmake g++ make curl && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git clone --depth 1 --branch v1.9.6 https://github.com/ggml-org/whisper.cpp.git whisper && \
    test "$(git -C whisper rev-parse HEAD)" = 96ec4d9823e9d0211944172da35f9f29134af990
WORKDIR /src/whisper
RUN cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON && \
    cmake --build build --config Release -j 2 --target whisper-cli
RUN curl -fsSL --retry 3 https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin -o models/ggml-base.bin && \
    echo '60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe  models/ggml-base.bin' | sha256sum -c -

FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/* && \
    useradd --uid 1000 --create-home manager && pip install --no-cache-dir uv==0.13.9
ENV HOME=/home/manager LD_LIBRARY_PATH=/home/manager/.local/share/whatsapp-mcp-whisper/build/bin
WORKDIR /app
COPY --from=bridge-build /out/whatsapp-bridge /app/whatsapp-bridge/whatsapp-bridge
COPY --from=whisper-build /src/whisper/build/bin/ /home/manager/.local/share/whatsapp-mcp-whisper/build/bin/
COPY --from=whisper-build /src/whisper/models/ggml-base.bin /home/manager/.local/share/whatsapp-mcp-whisper/models/ggml-base.bin
COPY manager/ /app/manager/
COPY whatsapp-mcp-server/ /app/whatsapp-mcp-server/
RUN mkdir -p /app/whatsapp-bridge/store /home/manager/.local/share/whatsapp-mcp/outbox && \
    chown -R manager:manager /app /home/manager && chmod 700 /app/whatsapp-bridge/store /home/manager/.local/share/whatsapp-mcp/outbox && \
    chmod 755 /app/manager/docker/entrypoint.sh
USER manager
WORKDIR /app/whatsapp-mcp-server
RUN uv sync --frozen --no-dev && uv pip install --python .venv/bin/python -r ../manager/requirements.txt
ENTRYPOINT ["/app/manager/docker/entrypoint.sh"]
