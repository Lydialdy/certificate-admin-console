6.1 
The problem is that old and new application instances run at the same time. If display_name is dropped, old instances will fail. Rolling back to the old version will also become impossible.

I would first add full_name without dropping the old column. Then I would keep both columns synchronized, including writes from old instances, and backfill the existing data. After verifying that the data is consistent, I would gradually switch reads to full_name while continuing to maintain both columns. The old column should only be dropped after all old instances are retired and the rollback window has ended.

6.2
Reducing the TTL only shortens the period during which stale data may be returned. It does not prevent A from writing ACTIVE into the cache after B has revoked the certificate.

I would keep certificate metadata in the cache but always read the certificate status directly from the primary database. B should commit the revocation before returning success. If the database is unavailable, the read should return an error rather than trust a cached ACTIVE value.

This ensures that any read starting after B returns success sees the committed revocation.

6.3
Normally, /report needs about 20 workers (1,000 × 0.02). When B becomes slow, each call times out after 100 ms. With three additional retries, a request can occupy a worker for 400 ms, creating a demand for 400 workers. Since A only has 50 workers, the shared pool becomes exhausted. Retries also put additional pressure on B.

I would give /report a separate worker pool with limited concurrency and a bounded queue. I would also reduce retries, set an overall request deadline, and use a circuit breaker to stop calling B when it is unhealthy.

When B is unavailable, /report should quickly return HTTP 503 instead of blocking workers. Other endpoints can continue using their own resources.
