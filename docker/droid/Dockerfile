# Use a Java 21 base so the DROID 6.9.10 jar runs without class-version errors.
# (openjdk:21-jdk-slim is unavailable on Docker Hub; using Eclipse Temurin 21 instead.)
FROM eclipse-temurin:21-jdk-jammy
WORKDIR /opt/droid

# Copy full DROID CLI distribution (jar + libs) extracted to ./dist.
COPY dist/ /opt/droid/

# Keep the container running; pipeline will exec the jar directly.
ENTRYPOINT ["sleep", "infinity"]
