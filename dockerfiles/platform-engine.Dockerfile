FROM ubuntu:22.04 AS build
RUN apt-get update && apt-get install -y --no-install-recommends clang make libsqlite3-dev libpq-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY engine/*.cc engine/*.h engine/makefile ./
COPY engine/tests ./tests
RUN make -j2 && make stability-tests && ./test_stability_investment && POSTGRES_HOSTADDR=127.0.0.1 POSTGRES_PORT=1 ./test_stability_postgres --unavailable && test -x test_stability_idle
FROM ubuntu:22.04
RUN apt-get update && apt-get install -y --no-install-recommends libsqlite3-0 libpq5 && rm -rf /var/lib/apt/lists/* && useradd --system --uid 10001 ekosim
COPY --from=build /build/main /app/main
WORKDIR /app
USER 10001
CMD ["/app/main"]
