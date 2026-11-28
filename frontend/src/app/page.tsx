"use client";

import { useEffect, useState } from "react";
import { api, AuthSession } from "@/lib/api";

function statusBadgeClass(status: string): string {
  if (status === "COMPLIANT" || status === "PASS" || status === "CONSENSUS_MATCH") return "badge badge-ok";
  if (status === "NON_COMPLIANT" || status === "FAIL" || status === "LEGAL_VIOLATION") return "badge badge-err";
  return "badge badge-warn";
}

export default function HomePage() {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [email, setEmail] = useState("officer@iris.gov.in");
  const [password, setPassword] = useState("Officer@123");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [tab, setTab] = useState<"inspections" | "admin">("inspections");
  const [inspections, setInspections] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<any | null>(null);
  const [results, setResults] = useState<any | null>(null);
  const [reports, setReports] = useState<any[]>([]);
  const [categories, setCategories] = useState<any[]>([]);

  // Upload state
  const [files, setFiles] = useState<FileList | null>(null);
  const [pdpArea, setPdpArea] = useState("80");
  const [enforceMin, setEnforceMin] = useState(false);

  // Review state
  const [reviewNotes, setReviewNotes] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");

  // Admin state
  const [rules, setRules] = useState<any[]>([]);
  const [complaints, setComplaints] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [yamlText, setYamlText] = useState("");

  async function loadInspections(tok: string) {
    const [list, cats] = await Promise.all([api.listInspections(tok), api.listCategories(tok)]);
    setInspections(list);
    setCategories(cats);
  }

  async function loadInspectionDetail(tok: string, id: string) {
    setSelectedId(id);
    const [d, r, rep] = await Promise.all([
      api.getInspection(tok, id),
      api.getResults(tok, id),
      api.getReports(tok, id),
    ]);
    setDetail(d);
    setResults(r);
    setReports(rep);
  }

  async function loadAdminData(tok: string) {
    const [r, c, a] = await Promise.all([
      api.listRules(tok),
      api.listComplaints(tok),
      api.listAuditLogs(tok),
    ]);
    setRules(r);
    setComplaints(c);
    setAuditLogs(a);
  }

  useEffect(() => {
    if (session && tab === "admin" && session.role === "ADMIN") {
      loadAdminData(session.access_token).catch((e) => setError(e.message));
    }
  }, [tab, session]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const s = await api.login(email, password);
      setSession(s);
      await loadInspections(s.access_token);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!session || !files || files.length === 0) return;
    setError(null);
    setBusy(true);
    try {
      const fd = new FormData();
      Array.from(files).forEach((f) => fd.append("files", f));
      if (pdpArea) fd.append("pdp_area_cm2", pdpArea);
      fd.append("enforce_batch_min", String(enforceMin));
      const created = await api.createInspection(session.access_token, fd);
      await loadInspections(session.access_token);
      await loadInspectionDetail(session.access_token, created.id);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleRunOcrAndEvaluate() {
    if (!session || !selectedId) return;
    setError(null);
    setBusy(true);
    try {
      await api.runOcr(session.access_token, selectedId);
      await api.evaluateInspection(session.access_token, selectedId);
      await loadInspections(session.access_token);
      await loadInspectionDetail(session.access_token, selectedId);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleReview(action: string) {
    if (!session || !selectedId) return;
    setError(null);
    setBusy(true);
    try {
      await api.submitReview(session.access_token, selectedId, {
        action,
        notes: reviewNotes || undefined,
        selected_category_id: action === "SELECT_CATEGORY" ? selectedCategory : undefined,
      });
      setReviewNotes("");
      await loadInspections(session.access_token);
      await loadInspectionDetail(session.access_token, selectedId);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateReport() {
    if (!session || !selectedId) return;
    setError(null);
    setBusy(true);
    try {
      await api.generateReport(session.access_token, selectedId);
      await loadInspectionDetail(session.access_token, selectedId);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handlePublishYaml(e: React.FormEvent) {
    e.preventDefault();
    if (!session || !yamlText.trim()) return;
    setError(null);
    setBusy(true);
    try {
      await api.compileYamlRule(session.access_token, yamlText);
      setYamlText("");
      await loadAdminData(session.access_token);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (!session) {
    return (
      <div className="container" style={{ maxWidth: 440, marginTop: 60 }}>
        <div className="card">
          <h2>IRIS — LMPC Compliance Portal</h2>
          {error && <div className="error-box">{error}</div>}
          <form onSubmit={handleLogin}>
            <div style={{ marginBottom: 12 }}>
              <label>Email</label>
              <input value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div style={{ marginBottom: 16 }}>
              <label>Password</label>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            <button type="submit" disabled={busy} style={{ width: "100%" }}>
              {busy ? "Signing in..." : "Sign In"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <>
      <header className="topbar">
        <h1>IRIS — Legal Metrology Compliance System</h1>
        <div className="row">
          <span>
            {session.full_name} ({session.role})
          </span>
          <button className="secondary" onClick={() => setSession(null)}>
            Sign Out
          </button>
        </div>
      </header>

      <main className="container">
        {error && <div className="error-box">{error}</div>}

        <div className="tabs">
          <button
            className={tab === "inspections" ? "" : "secondary"}
            onClick={() => setTab("inspections")}
          >
            Inspections
          </button>
          {session.role === "ADMIN" && (
            <button
              className={tab === "admin" ? "" : "secondary"}
              onClick={() => setTab("admin")}
            >
              Admin Console
            </button>
          )}
        </div>

        {tab === "inspections" && (
          <>
            <div className="grid-2">
              <div className="card">
                <h3>New Inspection Upload (1–8 Images)</h3>
                <form onSubmit={handleUpload}>
                  <div style={{ marginBottom: 10 }}>
                    <label>Product Label Images</label>
                    <input
                      type="file"
                      multiple
                      accept="image/jpeg,image/png,image/webp"
                      onChange={(e) => setFiles(e.target.files)}
                    />
                  </div>
                  <div className="row" style={{ marginBottom: 12 }}>
                    <div style={{ flex: 1 }}>
                      <label>PDP Area (cm²)</label>
                      <input value={pdpArea} onChange={(e) => setPdpArea(e.target.value)} />
                    </div>
                    <div style={{ flex: 1 }}>
                      <label>Strict 6-of-8 Batch Gate</label>
                      <select
                        value={String(enforceMin)}
                        onChange={(e) => setEnforceMin(e.target.value === "true")}
                      >
                        <option value="false">Allow &lt; 6 frames (Dev/Single)</option>
                        <option value="true">Enforce 6 of 8 minimum</option>
                      </select>
                    </div>
                  </div>
                  <button type="submit" disabled={busy || !files?.length}>
                    Upload &amp; Run Quality Gate
                  </button>
                </form>
              </div>

              <div className="card">
                <h3>Inspection History</h3>
                <table>
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Status</th>
                      <th>Category</th>
                      <th>Frames</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {inspections.map((item) => (
                      <tr key={item.id}>
                        <td>{item.id.slice(0, 8)}</td>
                        <td>
                          <span className={statusBadgeClass(item.status)}>{item.status}</span>
                        </td>
                        <td>{item.category_id || "—"}</td>
                        <td>{item.image_count}</td>
                        <td>
                          <button
                            className="secondary"
                            onClick={() => loadInspectionDetail(session.access_token, item.id)}
                          >
                            Open
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {detail && results && (
              <div className="card">
                <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
                  <div>
                    <h3 style={{ marginBottom: 4 }}>
                      Inspection {detail.id.slice(0, 8)}{" "}
                      <span className={statusBadgeClass(results.status)}>{results.status}</span>
                    </h3>
                    <div style={{ color: "var(--muted)", fontSize: 12 }}>
                      Reason: {results.decision_reason || "—"} | Category: {results.category_id || "Unassigned"} |
                      Rule Version: {results.locked_rule_version_id?.slice(0, 8) || "—"}
                    </div>
                  </div>
                  <div className="row">
                    <button onClick={handleRunOcrAndEvaluate} disabled={busy}>
                      Run OCR &amp; Evaluate
                    </button>
                    <button className="secondary" onClick={handleGenerateReport} disabled={busy}>
                      Generate Report
                    </button>
                  </div>
                </div>

                <h4>Uploaded Frames (Stage 1 &amp; 2)</h4>
                <table style={{ marginBottom: 16 }}>
                  <thead>
                    <tr>
                      <th>Frame</th>
                      <th>Quality</th>
                      <th>Blur</th>
                      <th>Glare</th>
                      <th>Text Height</th>
                      <th>Framing</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.images.map((img: any) => (
                      <tr key={img.id}>
                        <td>#{img.frame_index}</td>
                        <td>
                          <span className={statusBadgeClass(img.quality_status)}>{img.quality_status}</span>
                        </td>
                        <td>{img.quality_metrics?.blur_score ?? "—"}</td>
                        <td>{img.quality_metrics?.glare_ratio ?? "—"}</td>
                        <td>{img.quality_metrics?.estimated_text_height_px ?? "—"} px</td>
                        <td>{img.quality_metrics?.framing_ratio ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <div className="grid-2">
                  <div>
                    <h4>Fused Evidence (Stage 5)</h4>
                    <table>
                      <thead>
                        <tr>
                          <th>Field</th>
                          <th>Status</th>
                          <th>Value</th>
                          <th>Conf</th>
                        </tr>
                      </thead>
                      <tbody>
                        {results.evidences.map((ev: any) => (
                          <tr key={ev.id}>
                            <td>{ev.field_name}</td>
                            <td>
                              <span className={statusBadgeClass(ev.resolution_status)}>
                                {ev.resolution_status}
                              </span>
                            </td>
                            <td>
                              {ev.resolved_value || "—"} {ev.unit || ""}
                            </td>
                            <td>{ev.confidence != null ? ev.confidence.toFixed(2) : "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div>
                    <h4>Rule Findings (Stage 9)</h4>
                    <table>
                      <thead>
                        <tr>
                          <th>Rule</th>
                          <th>Status</th>
                          <th>Message</th>
                        </tr>
                      </thead>
                      <tbody>
                        {results.findings.map((f: any) => (
                          <tr key={f.id}>
                            <td>{f.rule_code}</td>
                            <td>
                              <span className={statusBadgeClass(f.status)}>{f.status}</span>
                            </td>
                            <td>{f.message}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <h4 style={{ marginTop: 16 }}>Officer Review</h4>
                <div className="row" style={{ marginBottom: 8 }}>
                  <input
                    placeholder="Review notes..."
                    value={reviewNotes}
                    onChange={(e) => setReviewNotes(e.target.value)}
                    style={{ flex: 2 }}
                  />
                  <select
                    value={selectedCategory}
                    onChange={(e) => setSelectedCategory(e.target.value)}
                    style={{ flex: 1 }}
                  >
                    <option value="">Select category (if ambiguous)...</option>
                    {categories.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="row">
                  <button onClick={() => handleReview("ACCEPT")} disabled={busy}>
                    Accept
                  </button>
                  <button
                    className="secondary"
                    onClick={() => handleReview("SELECT_CATEGORY")}
                    disabled={busy || !selectedCategory}
                  >
                    Assign Category &amp; Re-evaluate
                  </button>
                  <button
                    className="secondary"
                    onClick={() => handleReview("OVERRIDE_COMPLIANT")}
                    disabled={busy}
                  >
                    Override Compliant
                  </button>
                  <button
                    className="danger"
                    onClick={() => handleReview("OVERRIDE_NON_COMPLIANT")}
                    disabled={busy}
                  >
                    Override Non-Compliant
                  </button>
                  <button
                    className="secondary"
                    onClick={() => handleReview("REQUEST_REINSPECTION")}
                    disabled={busy}
                  >
                    Request Re-inspection
                  </button>
                </div>

                {reports.length > 0 && (
                  <div style={{ marginTop: 16 }}>
                    <h4>Generated Reports</h4>
                    <ul>
                      {reports.map((rep) => (
                        <li key={rep.id}>
                          <strong>{rep.report_number}</strong> — {rep.terminal_status} (
                          {new Date(rep.created_at).toLocaleString()})
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </>
        )}

        {tab === "admin" && session.role === "ADMIN" && (
          <div className="grid-2">
            <div className="card">
              <h3>Publish YAML Rule Version</h3>
              <form onSubmit={handlePublishYaml}>
                <textarea
                  rows={10}
                  placeholder="Paste LMPC YAML rule definition..."
                  value={yamlText}
                  onChange={(e) => setYamlText(e.target.value)}
                  style={{ fontFamily: "monospace", marginBottom: 10 }}
                />
                <button type="submit" disabled={busy || !yamlText.trim()}>
                  Compile &amp; Publish Rule Version
                </button>
              </form>

              <h4 style={{ marginTop: 16 }}>Active Rule Versions</h4>
              <table>
                <thead>
                  <tr>
                    <th>Rule Set</th>
                    <th>Version</th>
                    <th>Effective From</th>
                    <th>Rules</th>
                  </tr>
                </thead>
                <tbody>
                  {rules.map((r) => (
                    <tr key={r.id}>
                      <td>{r.rule_set_code}</td>
                      <td>{r.version}</td>
                      <td>{r.effective_from}</td>
                      <td>{r.rule_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="card">
              <h3>Non-Compliant Complaints</h3>
              <table style={{ marginBottom: 16 }}>
                <thead>
                  <tr>
                    <th>Inspection</th>
                    <th>Category</th>
                    <th>Reason</th>
                    <th>Violations</th>
                  </tr>
                </thead>
                <tbody>
                  {complaints.map((c) => (
                    <tr key={c.inspection_id}>
                      <td>{c.inspection_id.slice(0, 8)}</td>
                      <td>{c.category_id || "—"}</td>
                      <td>{c.decision_reason}</td>
                      <td>{c.violations.join(", ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <h4>Recent Audit Logs</h4>
              <table>
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Resource</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {auditLogs.slice(0, 15).map((log) => (
                    <tr key={log.id}>
                      <td>{log.action}</td>
                      <td>{log.resource_type}</td>
                      <td>{new Date(log.created_at).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </main>
    </>
  );
}
