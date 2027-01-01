# Ghostscript image for PDF/A normalization.
# Note: profiles/sRGB.icc is a placeholder; replace with a real ICC profile for strict PDF/A.
FROM debian:stable-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ghostscript ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY profiles/sRGB.icc /profiles/sRGB.icc

# Run as non-root inside the container.
RUN useradd -m appuser
USER appuser

ENTRYPOINT ["gs"]
