# OpenCaster headless, with the control API on port 8765 (see docs/command-line.md)
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 OPENCASTER_DATA=/data
COPY requirements.txt .
RUN grep -vi '^pyside6' requirements.txt > headless.txt \
    && pip install --no-cache-dir -r headless.txt
COPY media/spellbook.json media/
COPY spells spells
COPY opencaster opencaster
VOLUME /data
EXPOSE 8765
# like Ctrl+C: disconnects the wands before exiting
STOPSIGNAL SIGINT
# The first start turns on passive mode and lets the API be reached from outside the container.
ENTRYPOINT ["sh", "-c", "[ -f /data/settings.json ] || echo '{\"passive_mode\": true, \"api\": {\"host\": \"0.0.0.0\"}}' > /data/settings.json; exec python -m opencaster \"$@\"", "opencaster"]
