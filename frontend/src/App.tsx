import { useEffect, useMemo, useState } from "react";

type HealthResponse = {
  status: string;
};

type JobSearchResult = {
  id: string;
  title: string;
  company: string;
  location: string | null;
  employment_type: string | null;
  source_name: string;
  fit_score: number | null;
  keywords: string[];
};

type DashboardResponse = {
  ats_score_history: Array<{ date: string; score: number }>;
  fit_score_distribution: Array<{ bucket: string; count: number }>;
  application_funnel: Record<string, number>;
  top_keywords: Array<{ keyword: string; count: number }>;
};

type ApplicationItem = {
  id: string;
  job_title: string;
  company: string;
  status: string;
  last_event: string | null;
};

type NotificationItem = {
  id: string;
  subject: string | null;
  channel: string;
  status: string;
};

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

const demoResume = {
  filename: "alex-morgan-resume.pdf",
  atsScore: 68,
  optimizedScore: 82,
  fitScore: 92,
};

function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  return fetch(`${apiBaseUrl}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  }).then(async (response) => {
    if (!response.ok) {
      throw new Error(`Request failed: ${response.status}`);
    }
    return (await response.json()) as T;
  });
}

function StatCard({
  label,
  value,
  caption,
}: {
  label: string;
  value: string;
  caption: string;
}) {
  return (
    <section className="card">
      <p className="card-label">{label}</p>
      <p className="card-value">{value}</p>
      <p className="card-caption">{caption}</p>
    </section>
  );
}

function SectionTitle({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="section-title">
      <h2>{title}</h2>
      <p>{description}</p>
    </div>
  );
}

function MiniBarChart({ items }: { items: Array<{ label: string; value: number }> }) {
  const maxValue = Math.max(...items.map((item) => item.value), 1);

  return (
    <div className="chart">
      {items.map((item) => (
        <div className="chart-row" key={item.label}>
          <span className="chart-label">{item.label}</span>
          <div className="chart-bar-track">
            <div className="chart-bar-fill" style={{ width: `${(item.value / maxValue) * 100}%` }} />
          </div>
          <strong className="chart-value">{item.value}</strong>
        </div>
      ))}
    </div>
  );
}

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [jobs, setJobs] = useState<JobSearchResult[]>([]);
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const [healthResponse, jobsResponse, dashboardResponse, applicationsResponse, notificationsResponse] =
          await Promise.all([
            fetchJson<HealthResponse>("/healthz"),
            fetchJson<{ jobs: JobSearchResult[] }>("/jobs/search?query=python&location=remote&limit=3"),
            fetchJson<DashboardResponse>("/dashboard"),
            fetchJson<{ applications: ApplicationItem[] }>("/applications"),
            fetchJson<{ notifications: NotificationItem[] }>("/notifications"),
          ]);

        setHealth(healthResponse);
        setJobs(jobsResponse.jobs);
        setDashboard(dashboardResponse);
        setApplications(applicationsResponse.applications);
        setNotifications(notificationsResponse.notifications);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load dashboard");
      }
    };

    void load();
  }, []);

  const fitBars = useMemo(
    () =>
      dashboard?.fit_score_distribution.map((bucket) => ({
        label: bucket.bucket,
        value: bucket.count,
      })) ?? [],
    [dashboard],
  );

  return (
    <div className="app-shell">
      <header className="hero">
        <div>
          <p className="eyebrow">CareerCopilot AI</p>
          <h1>Resume analysis, job matching, and application tracking in one place.</h1>
          <p className="hero-copy">
            Built as a recruiter-ready product demo with FastAPI, React, PostgreSQL, and a
            straightforward workflow for ATS scoring, optimization, and notifications.
          </p>
        </div>

        <aside className="hero-panel">
          <p className="panel-label">Backend status</p>
          <p className={`status-pill ${health ? "status-ok" : "status-warn"}`}>
            {health ? health.status : "loading"}
          </p>
          <div className="stack">
            <div>
              <span className="panel-label">Resume</span>
              <strong>{demoResume.filename}</strong>
            </div>
            <div>
              <span className="panel-label">ATS score</span>
              <strong>{demoResume.atsScore} → {demoResume.optimizedScore}</strong>
            </div>
            <div>
              <span className="panel-label">Fit score</span>
              <strong>{demoResume.fitScore}</strong>
            </div>
          </div>
        </aside>
      </header>

      {error ? <div className="error-banner">API unavailable: {error}</div> : null}

      <main className="content-grid">
        <section className="span-2">
          <SectionTitle
            title="Core metrics"
            description="Track ATS progress, fit score quality, and application funnel performance."
          />
          <div className="stats-grid">
            <StatCard
              label="ATS improvement"
              value="+14"
              caption="Optimization increased the score from 68 to 82."
            />
            <StatCard
              label="High-fit jobs"
              value={String(jobs.length)}
              caption="Demo job search results from the backend."
            />
            <StatCard
              label="Applications"
              value={String(applications.length)}
              caption="Tracked across saved, applied, interviewing, and offer stages."
            />
          </div>
        </section>

        <section className="panel">
          <SectionTitle
            title="ATS score history"
            description="Simple trendline data returned from the dashboard API."
          />
          <MiniBarChart
            items={dashboard?.ats_score_history.map((entry) => ({
              label: entry.date,
              value: entry.score,
            })) ?? []}
          />
        </section>

        <section className="panel">
          <SectionTitle
            title="Fit score distribution"
            description="Buckets show where matched roles cluster."
          />
          <MiniBarChart items={fitBars} />
        </section>

        <section className="panel">
          <SectionTitle
            title="Top job matches"
            description="Sorted search results returned by /jobs/search."
          />
          <div className="list">
            {jobs.map((job) => (
              <article className="list-item" key={job.id}>
                <div>
                  <strong>{job.title}</strong>
                  <p>
                    {job.company} • {job.location ?? "Remote"} • {job.employment_type ?? "Full-time"}
                  </p>
                </div>
                <span className="score-badge">{job.fit_score ?? 0}%</span>
              </article>
            ))}
          </div>
        </section>

        <section className="panel">
          <SectionTitle
            title="Application tracker"
            description="Current mock workflow state from the applications API."
          />
          <div className="list">
            {applications.map((application) => (
              <article className="list-item" key={application.id}>
                <div>
                  <strong>{application.job_title}</strong>
                  <p>
                    {application.company} • {application.status}
                  </p>
                </div>
                <span className="tag">{application.last_event ?? "new"}</span>
              </article>
            ))}
          </div>
        </section>

        <section className="panel">
          <SectionTitle
            title="Notifications"
            description="Email events that would normally trigger on application changes."
          />
          <div className="list">
            {notifications.map((notification) => (
              <article className="list-item" key={notification.id}>
                <div>
                  <strong>{notification.subject ?? "Notification"}</strong>
                  <p>
                    {notification.channel} • {notification.status}
                  </p>
                </div>
                <span className="tag">{notification.channel}</span>
              </article>
            ))}
          </div>
        </section>

        <section className="panel span-2">
          <SectionTitle
            title="Backend endpoints"
            description="The frontend consumes the live API surface exposed by FastAPI."
          />
          <div className="endpoint-grid">
            {[
              ["GET /healthz", "Service health check"],
              ["GET /jobs/search", "Ranked job recommendations"],
              ["GET /dashboard", "ATS and funnel analytics"],
              ["GET /applications", "Application list"],
              ["GET /notifications", "Notification feed"],
            ].map(([route, description]) => (
              <div className="endpoint-card" key={route}>
                <strong>{route}</strong>
                <p>{description}</p>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
