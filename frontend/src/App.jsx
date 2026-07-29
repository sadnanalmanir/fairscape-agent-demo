import { useEffect, useMemo, useState } from 'react'
import { apiFetch, getStoredApiKey, persistApiKey } from './api'
import './App.css'

const EXAMPLE_GOALS = [
  'Run the complete fairscape-cli simple computation demo and summarize what was created.',
  'Step through the simple-computation RO-Crate workflow: create files, register dataset/software/computation, validate schemas, and build the subcrate.',
  'List the workspace and extract GUIDs from simple-computation if it exists.',
  'Reset the workspace, then run the full demo script and list generated artifacts.',
]

const WORKFLOW_STEPS = [
  { id: 1, title: 'Create local files', detail: 'input.csv + software.py' },
  { id: 2, title: 'RO-Crate create', detail: 'fairscape-cli rocrate create' },
  { id: 3, title: 'Register entities', detail: 'dataset · software · computation' },
  { id: 4, title: 'Schema & validate', detail: 'create-tabular · validate · infer' },
  { id: 5, title: 'Run computation', detail: 'python software.py → output.csv' },
  { id: 6, title: 'Build subcrate', detail: 'preview · croissant · evidence graph' },
]

function shortResult(text, max = 400) {
  if (!text) return ''
  if (text.length <= max) return text
  return text.slice(0, max) + '…'
}

function App() {
  const [goal, setGoal] = useState(EXAMPLE_GOALS[0])
  const [loading, setLoading] = useState(false)
  const [demoLoading, setDemoLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [demoResult, setDemoResult] = useState(null)
  const [error, setError] = useState(null)
  const [provider, setProvider] = useState(null)
  const [tools, setTools] = useState([])
  const [workspace, setWorkspace] = useState(null)
  const [activeTab, setActiveTab] = useState('agent')
  const [apiKeyInput, setApiKeyInput] = useState(() => getStoredApiKey())
  const [apiKeySaved, setApiKeySaved] = useState(() => Boolean(getStoredApiKey()))

  useEffect(() => {
    apiFetch('/provider')
      .then((r) => r.json())
      .then(setProvider)
      .catch(() => setProvider(null))

    apiFetch('/tools')
      .then((r) => r.json())
      .then((d) => setTools(d.tools || []))
      .catch(() => setTools([]))

    refreshWorkspace()
  }, [])

  function saveApiKey() {
    const k = persistApiKey(apiKeyInput)
    setApiKeyInput(k)
    setApiKeySaved(Boolean(k))
    setError(null)
    return k
  }

  /** Always sync the input box into sessionStorage before authenticated calls. */
  function ensureApiKeyForRequest() {
    const k = persistApiKey(apiKeyInput)
    setApiKeySaved(Boolean(k))
    if (provider?.auth_required && !k) {
      throw new Error(
        'This API requires APP_API_KEY. Paste the same secret from FastAPI Cloud → Environment Variables into “Deploy API key”, then Save or run again.'
      )
    }
    return k
  }

  async function refreshWorkspace() {
    try {
      const key = persistApiKey(apiKeyInput)
      const r = await apiFetch('/workspace?path=.', { apiKey: key })
      if (r.ok) {
        const data = await r.json()
        setWorkspace(data.listing)
      }
    } catch {
      /* ignore */
    }
  }

  async function parseError(response) {
    const data = await response.json().catch(() => ({}))
    if (typeof data.detail === 'string') return data.detail
    if (data.detail) return JSON.stringify(data.detail)
    return `HTTP ${response.status}`
  }

  async function runAgent() {
    if (!goal.trim()) return
    setLoading(true)
    setError(null)
    setResult(null)
    setDemoResult(null)
    setActiveTab('agent')

    try {
      const key = ensureApiKeyForRequest()
      const response = await apiFetch('/run', {
        method: 'POST',
        apiKey: key,
        body: JSON.stringify({ goal: goal.trim() }),
      })

      if (!response.ok) {
        throw new Error(await parseError(response))
      }

      const data = await response.json()
      setResult(data)
      await refreshWorkspace()
    } catch (err) {
      setError(err.message || 'Failed to reach the backend')
    } finally {
      setLoading(false)
    }
  }

  async function runScriptedDemo() {
    setDemoLoading(true)
    setError(null)
    setDemoResult(null)
    setResult(null)
    setActiveTab('demo')

    try {
      const key = ensureApiKeyForRequest()
      const response = await apiFetch('/run-demo?reset=true', {
        method: 'POST',
        apiKey: key,
      })
      if (!response.ok) {
        throw new Error(await parseError(response))
      }
      const data = await response.json()
      setDemoResult(data)
      await refreshWorkspace()
    } catch (err) {
      setError(err.message || 'Scripted demo failed')
    } finally {
      setDemoLoading(false)
    }
  }

  const toolCallCount = useMemo(() => {
    if (!result?.transcript) return 0
    return result.transcript.filter((e) => e.role === 'tool').length
  }, [result])

  return (
    <div className="app">
      <header>
        <div className="brand">
          <span className="pill">Groq · Agent Harness</span>
          <h1>Fairscape-CLI Complete Demo</h1>
          <p className="subtitle">
            Full-stack demo of the observe–reason–act harness. The agent calls real{' '}
            <code>fairscape-cli</code> tools to package research data as FAIR RO-Crates —
            following the{' '}
            <a
              href="https://fairscape.github.io/fairscape-cli/workflows/complete-demo/"
              target="_blank"
              rel="noreferrer"
            >
              official complete workflow demo
            </a>
            .
          </p>
        </div>

        <div className="status-card">
          <div className="status-row">
            <span className="label">Provider</span>
            <span className="value mono">
              {provider?.provider || 'groq'}
              {provider?.api_key_set ? (
                <span className="ok"> · key set</span>
              ) : (
                <span className="warn"> · key missing</span>
              )}
            </span>
          </div>
          <div className="status-row">
            <span className="label">Model</span>
            <span className="value mono">{provider?.model || '…'}</span>
          </div>
          <div className="status-row">
            <span className="label">Tools</span>
            <span className="value mono">{provider?.tool_count ?? tools.length}</span>
          </div>
          <div className="status-row">
            <span className="label">Env</span>
            <span className="value mono">{provider?.app_env || 'development'}</span>
          </div>
          {provider?.auth_required && (
            <div className="api-key-box">
              <label htmlFor="api-key">
                Deploy API key{' '}
                <span className="muted">
                  (must match server <code>APP_API_KEY</code>)
                </span>
              </label>
              <div className="api-key-row">
                <input
                  id="api-key"
                  type="password"
                  value={apiKeyInput}
                  onChange={(e) => {
                    setApiKeyInput(e.target.value)
                    setApiKeySaved(false)
                  }}
                  onBlur={saveApiKey}
                  placeholder="Paste APP_API_KEY from API dashboard"
                  autoComplete="off"
                />
                <button
                  type="button"
                  className="secondary-btn"
                  onClick={() => {
                    saveApiKey()
                    refreshWorkspace()
                  }}
                >
                  Save
                </button>
              </div>
              <p className="api-key-hint">
                {apiKeySaved ? (
                  <span className="ok">Key saved for this browser tab — sent as X-API-Key.</span>
                ) : (
                  <span className="warn">
                    Paste the key, click Save (or run — it auto-saves), then retry.
                  </span>
                )}
              </p>
            </div>
          )}
        </div>
      </header>

      <section className="workflow-panel">
        <h2>Complete workflow (Step 1 — simple computation)</h2>
        <ol className="workflow-steps">
          {WORKFLOW_STEPS.map((s) => (
            <li key={s.id}>
              <strong>{s.title}</strong>
              <span>{s.detail}</span>
            </li>
          ))}
        </ol>
        <p className="hint">
          Optional steps 2–3 (BioProject import + release crate) are available as tools:
          <code> import_bioproject</code>, <code>build_release</code>, <code>build_datasheet</code>.
        </p>
      </section>

      <section className="input-section">
        <div className="tabs">
          <button
            className={activeTab === 'agent' ? 'tab active' : 'tab'}
            onClick={() => setActiveTab('agent')}
            type="button"
          >
            Agent harness
          </button>
          <button
            className={activeTab === 'demo' ? 'tab active' : 'tab'}
            onClick={() => setActiveTab('demo')}
            type="button"
          >
            Scripted CLI demo
          </button>
          <button
            className={activeTab === 'tools' ? 'tab active' : 'tab'}
            onClick={() => setActiveTab('tools')}
            type="button"
          >
            Tool catalog ({tools.length || provider?.tool_count || 0})
          </button>
          <button
            className={activeTab === 'workspace' ? 'tab active' : 'tab'}
            onClick={() => {
              setActiveTab('workspace')
              refreshWorkspace()
            }}
            type="button"
          >
            Workspace
          </button>
        </div>

        {activeTab === 'agent' && (
          <>
            <label htmlFor="goal">Goal for the Groq agent</label>
            <textarea
              id="goal"
              rows={3}
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              placeholder="Describe what you want the Fairscape agent to do…"
              disabled={loading || demoLoading}
            />

            <div className="examples">
              {EXAMPLE_GOALS.map((ex) => (
                <button
                  key={ex}
                  className="example-btn"
                  onClick={() => setGoal(ex)}
                  disabled={loading || demoLoading}
                  type="button"
                >
                  {ex.length > 72 ? ex.slice(0, 72) + '…' : ex}
                </button>
              ))}
            </div>

            <div className="actions">
              <button
                className="run-btn"
                onClick={runAgent}
                disabled={loading || demoLoading || !goal.trim()}
                type="button"
              >
                {loading ? 'Running harness…' : 'Run Agent'}
              </button>
              <button
                className="secondary-btn"
                onClick={runScriptedDemo}
                disabled={loading || demoLoading}
                type="button"
              >
                {demoLoading ? 'Running CLI…' : 'Run scripted demo (no LLM)'}
              </button>
            </div>
          </>
        )}

        {activeTab === 'demo' && (
          <div className="demo-panel">
            <p>
              Executes the full simple-computation sequence by calling the same harness tools
              (reset workspace → create files → register → schema → compute → build subcrate)
              <strong> without</strong> calling Groq. Ideal for verifying <code>fairscape-cli</code>.
            </p>
            <button
              className="run-btn"
              onClick={runScriptedDemo}
              disabled={loading || demoLoading}
              type="button"
            >
              {demoLoading ? 'Running CLI…' : 'Run scripted complete demo'}
            </button>
          </div>
        )}

        {activeTab === 'tools' && (
          <div className="tools-grid">
            {tools.length === 0 && <p className="muted">Loading tools…</p>}
            {tools.map((t) => (
              <article key={t.name} className="tool-card">
                <h3 className="mono">{t.name}</h3>
                <p>{t.description}</p>
              </article>
            ))}
          </div>
        )}

        {activeTab === 'workspace' && (
          <div className="workspace-panel">
            <div className="actions">
              <button className="secondary-btn" onClick={refreshWorkspace} type="button">
                Refresh
              </button>
            </div>
            <pre className="listing">{workspace || '(empty workspace)'}</pre>
          </div>
        )}
      </section>

      {error && (
        <div className="error">
          <strong>Error:</strong> {error}
        </div>
      )}

      {result && (
        <section className="result-section">
          <div className={`final ${result.success ? 'success' : 'fail'}`}>
            <h2>Final answer</h2>
            <p className="answer">{result.final_answer}</p>
            <span className="meta">
              {result.provider}/{result.model} · {result.steps_taken} LLM steps ·{' '}
              {toolCallCount} tool calls
            </span>
          </div>

          <h2 className="transcript-title">Harness transcript</h2>
          <p className="muted">
            Each block is one observe–reason–act cycle: the model reasons, requests tools, and
            the harness executes <code>fairscape-cli</code>.
          </p>
          <div className="transcript">
            {result.transcript.map((entry, idx) => (
              <div key={idx} className={`entry ${entry.role}`}>
                {entry.role === 'assistant' && (
                  <>
                    <div className="badge">Step {entry.step} · Reasoning</div>
                    {entry.content && <p className="content">{entry.content}</p>}
                    {entry.tool_calls?.length > 0 && (
                      <div className="tool-calls">
                        {entry.tool_calls.map((tc, i) => (
                          <div key={i} className="tool-call">
                            <code>
                              → {tc.name}({tc.arguments})
                            </code>
                          </div>
                        ))}
                      </div>
                    )}
                  </>
                )}

                {entry.role === 'tool' && (
                  <>
                    <div className="badge">Tool result · {entry.name}</div>
                    <p className="content args mono">
                      args: {JSON.stringify(entry.arguments)}
                    </p>
                    <pre className="tool-result">{shortResult(entry.result, 1200)}</pre>
                  </>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {demoResult && (
        <section className="result-section">
          <div className={`final ${demoResult.success ? 'success' : 'fail'}`}>
            <h2>Scripted demo</h2>
            <p className="answer">
              {demoResult.success
                ? 'Complete simple-computation workflow finished successfully.'
                : 'Demo finished with errors — inspect the log below.'}
            </p>
            <span className="meta mono">{demoResult.workspace}</span>
          </div>
          <h2 className="transcript-title">CLI log</h2>
          <pre className="listing tall">{demoResult.output}</pre>
          <h2 className="transcript-title">Workspace listing</h2>
          <pre className="listing">{demoResult.listing}</pre>
        </section>
      )}

      <footer>
        <p>
          Backend: Python · FastAPI · Groq · fairscape-cli &nbsp;|&nbsp; Frontend: React · Vite
        </p>
        <p className="muted">
          Docs:{' '}
          <a href="https://fairscape.github.io/fairscape-cli/" target="_blank" rel="noreferrer">
            fairscape-cli
          </a>{' '}
          ·{' '}
          <a href="https://github.com/fairscape/fairscape-cli" target="_blank" rel="noreferrer">
            GitHub
          </a>
        </p>
      </footer>
    </div>
  )
}

export default App
