import React, {
  useState, useEffect, useRef
} from "react";
import {createRoot} from "react-dom/client";
import "./style.css";

const API = "http://127.0.0.1:8000/api";

const ACTORS = {
  "alice@east.test": {
    name: "Alice",
    tenant: "East",
    timezone: "Australia/Sydney"
  },
  "bob@west.test": {
    name: "Bob",
    tenant: "West",
    timezone: "Australia/Perth"
  }
};

function Status({value}) {
  return (
    <span className={`badge ${value.toLowerCase()}`}>
      <span className="status-dot"/>
      {value}
    </span>
  );
}

function App() {
  const [actor, setActor] = useState("alice@east.test");
  const [search, setSearch] = useState("");
  const [keyword, setKeyword] = useState("");
  const [sort, setSort] = useState("issue_date");
  const [direction, setDirection] = useState("desc");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const [data, setData] = useState({items: [], total: 0});
  const [courses, setCourses] = useState([]);
  const [course, setCourse] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [outcomes, setOutcomes] = useState(null);
  const [revision, setRevision] = useState(0);
  const [confirmRevoke, setConfirmRevoke] = useState(false);

  const lock = useRef(false);
  const retry = useRef(null);
  const detailVersion = useRef(0);

  const current = ACTORS[actor];

  async function request(path, options = {}) {
    const response = await fetch(API + path, {
      ...options,
      headers: {
        "X-Actor": actor,
        "Content-Type": "application/json",
        ...options.headers
      }
    });

    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      try {
        const body = await response.json();
        if (typeof body.detail === "string") {
          message = body.detail;
        }
      } catch {}
      throw new Error(message);
    }

    return response;
  }

  useEffect(() => {
    const timer = setTimeout(() => {
      setKeyword(search);
      setPage(1);
    }, 250);

    return () => clearTimeout(timer);
  }, [search]);

  const query = new URLSearchParams({
    search: keyword,
    sort,
    direction
  }).toString();

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    setLoading(true);
    setError("");

    request(
      `/certificates?${query}&page=${page}&page_size=${size}`,
      {signal: controller.signal}
    )
      .then(r => r.json())
      .then(result => {
        if (active) setData(result);
      })
      .catch(e => {
        if (active && e.name !== "AbortError") {
          setData({items: [], total: 0});
          setError(e.message);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [actor, query, page, size, revision]);

  useEffect(() => {
    let active = true;

    setCourses([]);
    setCourse("");

    request("/courses")
      .then(r => r.json())
      .then(result => {
        if (active) {
          setCourses(result);
          setCourse(result[0]?.id || "");
        }
      })
      .catch(e => {
        if (active) setError(e.message);
      });

    return () => { active = false; };
  }, [actor]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timer);
  }, [notice]);

  function closeDetail() {
    detailVersion.current++;
    setDetail(null);
    setDetailLoading(false);
    setConfirmRevoke(false);
  }

  function changeActor(value) {
    if (lock.current) return;

    closeDetail();
    setActor(value);
    setCourses([]);
    setCourse("");
    setData({items: [], total: 0});
    setOutcomes(null);
    setError("");
    setNotice("");
    setSearch("");
    setKeyword("");
    setPage(1);
    retry.current = null;
  }

  function changeSort(value) {
    setSort(value);
    setPage(1);
  }

  async function issue() {
    if (lock.current || !course) return;

    lock.current = true;
    setBusy("issue");
    setError("");
    setOutcomes(null);

    const signature = `${actor}:${course}`;

    if (retry.current?.signature !== signature) {
      retry.current = {
        signature,
        key: crypto.randomUUID()
      };
    }

    try {
      const response = await request("/bulk-issue", {
        method: "POST",
        headers: {
          "Idempotency-Key": retry.current.key
        },
        body: JSON.stringify({
          course_id: Number(course)
        })
      });

      const result = await response.json();

      setOutcomes(result);
      retry.current = null;
      setPage(1);
      setRevision(v => v + 1);
      setNotice("Bulk issuance completed.");

    } catch(e) {
      setError(
        e.message + ". Retry uses the same operation key."
      );
    } finally {
      lock.current = false;
      setBusy("");
    }
  }

  async function openDetail(id) {
    const version = ++detailVersion.current;

    setDetail(null);
    setDetailLoading(true);
    setConfirmRevoke(false);

    try {
      const response = await request(`/certificates/${id}`);
      const result = await response.json();

      if (version === detailVersion.current) {
        setDetail(result);
      }
    } catch(e) {
      if (version === detailVersion.current) {
        setError(e.message);
      }
    } finally {
      if (version === detailVersion.current) {
        setDetailLoading(false);
      }
    }
  }

  async function revoke() {
    if (lock.current || !detail) return;

    lock.current = true;
    setBusy("revoke");
    setError("");

    try {
      await request(
        `/certificates/${detail.id}/revoke`,
        {method: "POST"}
      );

      setConfirmRevoke(false);
      await openDetail(detail.id);
      setRevision(v => v + 1);
      setNotice("Certificate revoked successfully.");

    } catch(e) {
      setError(e.message);
    } finally {
      lock.current = false;
      setBusy("");
    }
  }

  async function exportCSV() {
    if (lock.current) return;

    lock.current = true;
    setBusy("export");
    setError("");

    try {
      const response = await request(
        `/certificates/export?${query}`
      );

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");

      link.href = url;
      link.download = `certificates-${current.tenant.toLowerCase()}.csv`;

      document.body.appendChild(link);
      link.click();
      link.remove();

      setTimeout(() => URL.revokeObjectURL(url), 1000);

      setNotice("CSV export completed.");

    } catch(e) {
      setError(e.message);
    } finally {
      lock.current = false;
      setBusy("");
    }
  }

  const totalPages = Math.max(
    1, Math.ceil(data.total / size)
  );

  const outcomeCounts = ["issued", "skipped", "failed"]
    .map(status => ({
      status,
      count: outcomes?.outcomes.filter(
        o => o.status === status
      ).length || 0
    }));

  return (
    <div className="app">

      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">C</div>
          <div>
            <strong>Certify</strong>
            <small>Administration</small>
          </div>
        </div>

        <div className="nav-label">WORKSPACE</div>

        <div className="nav-active">
          <span>▤</span> Certificates
        </div>

        <div className="sidebar-info">
          <div className="nav-label">CURRENT TENANT</div>
          <strong>{current.tenant} Workspace</strong>
          <small>{current.timezone}</small>
        </div>

        <div className="sidebar-footer">
          <div className="avatar">
            {current.name[0]}
          </div>
          <div>
            <strong>{current.name}</strong>
            <small>Tenant administrator</small>
          </div>
        </div>
      </aside>

      <div className="workspace">

        <header className="topbar">
          <div className="breadcrumb">
            Administration <span>/</span> Certificates
          </div>

          <label className="actor-select">
            <span>Workspace</span>
            <select
              value={actor}
              disabled={!!busy}
              onChange={e => changeActor(e.target.value)}
            >
              <option value="alice@east.test">
                East · Alice
              </option>
              <option value="bob@west.test">
                West · Bob
              </option>
            </select>
          </label>
        </header>

        <main>

          <div className="page-heading">
            <div>
              <div className="eyebrow">LEARNING OPERATIONS</div>
              <h1>Certificates</h1>
              <p className="muted">
                Manage learner credentials across your workspace.
              </p>
            </div>

            <button
              className="secondary"
              disabled={!!busy || loading}
              onClick={exportCSV}
            >
              {busy === "export" ? "Exporting..." : "↓ Export CSV"}
            </button>
          </div>

          <div className="stats">

            <div className="stat-card">
              <span className="stat-label">Matching certificates</span>
              <strong>{loading ? "—" : data.total}</strong>
              <small>Current search results</small>
            </div>

            <div className="stat-card">
              <span className="stat-label">Available courses</span>
              <strong>{courses.length}</strong>
              <small>Within current tenant</small>
            </div>

            <div className="stat-card">
              <span className="stat-label">Workspace</span>
              <strong>{current.tenant}</strong>
              <small>{current.timezone}</small>
            </div>

          </div>

          {error && (
            <div className="alert error" role="alert">
              <span>{error}</span>
              <button onClick={() => setError("")}>×</button>
            </div>
          )}

          {notice && (
            <div className="alert success" role="status">
              <span>{notice}</span>
              <button onClick={() => setNotice("")}>×</button>
            </div>
          )}

          <section className="panel issue-panel">
            <div>
              <h2>Bulk issuance</h2>
              <p className="muted">
                Issue certificates to all eligible learners in a course.
              </p>
            </div>

            <div className="issue-actions">
              <select
                aria-label="Select course"
                value={course}
                disabled={!!busy}
                onChange={e => setCourse(e.target.value)}
              >
                {!courses.length && (
                  <option value="">No courses available</option>
                )}
                {courses.map(c => (
                  <option key={c.id} value={c.id}>
                    {c.title}
                  </option>
                ))}
              </select>

              <button
                className="primary"
                disabled={!!busy || !course}
                onClick={issue}
              >
                {busy === "issue" ? "Issuing..." : "+ Issue certificates"}
              </button>
            </div>
          </section>

          {outcomes && (
            <section className="panel outcomes">
              <div className="panel-heading">
                <div>
                  <h2>Issuance results</h2>
                  <p className="muted operation-id">
                    Operation: {outcomes.operation_id}
                  </p>
                </div>
                <button
                  className="secondary"
                  onClick={() => setOutcomes(null)}
                >
                  Dismiss
                </button>
              </div>

              <div className="outcome-summary">
                {outcomeCounts.map(o => (
                  <div key={o.status}>
                    <strong>{o.count}</strong>
                    <Status value={o.status}/>
                  </div>
                ))}
              </div>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Learner</th>
                      <th>Outcome</th>
                      <th>Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {outcomes.outcomes.map(o => (
                      <tr key={o.learner_id}>
                        <td>{o.learner_name}</td>
                        <td><Status value={o.status}/></td>
                        <td>
                          {o.reason || o.serial || "Completed"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="panel certificate-panel">

            <div className="panel-heading">
              <div>
                <h2>Certificate registry</h2>
                <p className="muted">
                  Search and review certificates issued in this tenant.
                </p>
              </div>
              <button
                className="secondary"
                disabled={loading}
                onClick={() => setRevision(v => v + 1)}
              >
                Refresh
              </button>
            </div>

            <div className="filters">
              <div className="search-box">
                <span>⌕</span>
                <input
                  aria-label="Search certificates"
                  placeholder="Search learner or serial number"
                  value={search}
                  onChange={e => setSearch(e.target.value)}
                />
                {search && (
                  <button onClick={() => setSearch("")}>×</button>
                )}
              </div>

              <select
                aria-label="Sort field"
                value={sort}
                onChange={e => changeSort(e.target.value)}
              >
                <option value="issue_date">Issue date</option>
                <option value="learner_name">Learner name</option>
                <option value="serial">Serial number</option>
                <option value="course_title">Course title</option>
                <option value="status">Status</option>
              </select>

              <select
                aria-label="Sort direction"
                value={direction}
                onChange={e => {
                  setDirection(e.target.value);
                  setPage(1);
                }}
              >
                <option value="desc">Descending</option>
                <option value="asc">Ascending</option>
              </select>
            </div>

            {loading ? (
              <div className="empty-state" role="status">
                <div className="spinner"/>
                <h3>Loading certificates</h3>
                <p>Please wait a moment.</p>
              </div>
            ) : error && data.items.length === 0 ? (
              <div className="empty-state">
                <h3>Unable to load certificates</h3>
                <button
                  className="secondary"
                  onClick={() => setRevision(v => v + 1)}
                >
                  Retry
                </button>
              </div>
            ) : data.items.length === 0 ? (
              <div className="empty-state">
                <div className="empty-icon">▤</div>
                <h3>No certificates found</h3>
                <p>Try another search or issue certificates.</p>
                <button
                  className="secondary"
                  onClick={() => setSearch("")}
                >
                  Clear search
                </button>
              </div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Learner</th>
                      <th>Course</th>
                      <th>Serial number</th>
                      <th>Local issue time</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map(c => (
                      <tr key={c.id}>
                        <td>
                          <div className="learner">
                            <div className="learner-avatar">
                              {c.learner_name[0]}
                            </div>
                            <strong>{c.learner_name}</strong>
                          </div>
                        </td>
                        <td>{c.course_title}</td>
                        <td className="serial">{c.serial}</td>
                        <td>{c.local_issued_at}</td>
                        <td><Status value={c.status}/></td>
                        <td>
                          <button
                            className="text-button"
                            disabled={!!busy}
                            onClick={() => openDetail(c.id)}
                          >
                            View →
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <footer className="pagination">
              <span className="muted">
                {data.total
                  ? `${(page-1)*size+1}–${Math.min(page*size,data.total)} of ${data.total}`
                  : "0 records"}
              </span>

              <div className="pagination-controls">
                <select
                  aria-label="Rows per page"
                  value={size}
                  onChange={e => {
                    setSize(Number(e.target.value));
                    setPage(1);
                  }}
                >
                  <option value="10">10 / page</option>
                  <option value="20">20 / page</option>
                  <option value="50">50 / page</option>
                  <option value="100">100 / page</option>
                </select>

                <button
                  className="secondary"
                  disabled={page <= 1 || loading}
                  onClick={() => setPage(p => p-1)}
                >
                  Previous
                </button>

                <span>{page} / {totalPages}</span>

                <button
                  className="secondary"
                  disabled={page >= totalPages || loading}
                  onClick={() => setPage(p => p+1)}
                >
                  Next
                </button>
              </div>
            </footer>

          </section>

          <div className="workspace-footer">
            Tenant-scoped certificate administration ·
            All issue times are displayed in the tenant's local timezone.
          </div>

        </main>
      </div>

      {(detail || detailLoading) && (
        <div className="overlay">
          <div
            className="backdrop"
            onClick={() => !busy && closeDetail()}
          />

          <aside
            className="drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Certificate details"
          >
            <div className="drawer-heading">
              <div>
                <div className="eyebrow">CERTIFICATE RECORD</div>
                <h2>Certificate details</h2>
              </div>
              <button
                className="secondary"
                disabled={!!busy}
                onClick={closeDetail}
              >
                ×
              </button>
            </div>

            {detailLoading ? (
              <div className="empty-state">
                <div className="spinner"/>
                Loading details...
              </div>
            ) : (
              <>
                <div className="detail-status">
                  <Status value={detail.status}/>
                </div>

                <dl className="detail-fields">
                  <dt>Serial number</dt>
                  <dd className="serial">{detail.serial}</dd>

                  <dt>Learner</dt>
                  <dd>{detail.learner_name}</dd>

                  <dt>Course</dt>
                  <dd>{detail.course_title}</dd>

                  <dt>Local issue time</dt>
                  <dd>{detail.local_issued_at}</dd>

                  <dt>Timezone</dt>
                  <dd>{current.timezone}</dd>

                  <dt>Original UTC timestamp</dt>
                  <dd>{detail.issued_at}</dd>
                </dl>

                <h3>Audit history</h3>

                <div className="timeline">
                  {detail.audit.map((a,i) => (
                    <div className="timeline-item" key={i}>
                      <strong>{a.action}</strong>
                      <span>{a.actor}</span>
                      <small>{a.created_at}</small>
                    </div>
                  ))}
                </div>

                {detail.status === "ACTIVE" && (
                  <div className="danger-zone">
                    <h3>Revoke certificate</h3>
                    <p>
                      Revocation changes the certificate status
                      and creates an audit event.
                    </p>

                    {!confirmRevoke ? (
                      <button
                        className="danger-outline"
                        disabled={!!busy}
                        onClick={() => setConfirmRevoke(true)}
                      >
                        Revoke certificate
                      </button>
                    ) : (
                      <>
                        <p><strong>Confirm revocation?</strong></p>
                        <div className="issue-actions">
                          <button
                            className="secondary"
                            disabled={!!busy}
                            onClick={() => setConfirmRevoke(false)}
                          >
                            Cancel
                          </button>
                          <button
                            className="danger"
                            disabled={!!busy}
                            onClick={revoke}
                          >
                            {busy === "revoke"
                              ? "Revoking..."
                              : "Confirm revoke"}
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                )}

                {error && (
                  <div className="alert error" role="alert">
                    {error}
                  </div>
                )}
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App/>);
