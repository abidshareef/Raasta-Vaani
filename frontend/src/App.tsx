import { useRef, useState } from 'react'
import './App.css'

type Language = 'en' | 'hi' | 'te'
type FieldKey =
  | 'existing_vehicle_number'
  | 'replacement_vehicle_number'
  | 'ewb_number'
  | 'location'
  | 'breakdown_reason'
  | 'remaining_distance_km'
type Fields = Record<FieldKey, string>
type Message = { role: 'driver' | 'assistant'; text: string }

const fieldOrder: FieldKey[] = [
  'existing_vehicle_number',
  'replacement_vehicle_number',
  'ewb_number',
  'location',
  'breakdown_reason',
  'remaining_distance_km',
]

const copy = {
  en: {
    title: 'Your route, back on track.',
    subtitle: 'A clear next step when a vehicle breaks down.',
    start: 'Start a breakdown report',
    language: 'Language',
    demo: 'Try sample details',
    empty: 'Enter the breakdown details, or use the microphone beside a field. We will validate everything before asking you to confirm.',
    fields: ['Existing vehicle', 'Replacement vehicle', 'E-Way Bill number', 'Breakdown location', 'Breakdown reason', 'Remaining distance (km)'],
    save: 'Save details',
    listen: 'Speak',
    listening: 'Listening…',
    browser: 'Browser speech',
    demoMode: 'Text / demo mode',
    confirm: 'Confirm details',
    authorize: 'Authorize simulated update',
    cancel: 'Cancel workflow',
    simulated: 'This will run a simulation only. Nothing is submitted to GSTN.',
    dashboard: 'Fleet overview',
    driver: 'Driver workspace',
    active: 'Active cases',
    pending: 'Awaiting review',
    completed: 'Simulations completed',
    noCases: 'No breakdown cases yet.',
    report: 'Download PDF report',
    result: 'Simulation complete',
    newWorkflow: 'Start another workflow',
    review: 'Review your details',
    status: 'Workflow status',
    messages: 'Conversation',
    microphoneDenied: 'Microphone access was not available. You can continue by typing.',
    saveBeforeConfirm: 'Save your edits before confirming these details.',
    saveBeforeAuthorize: 'Details changed after confirmation. Save and confirm them again before authorization.',
  },
  hi: {
    title: 'आपकी यात्रा फिर से सही राह पर।',
    subtitle: 'वाहन खराब होने पर अगला कदम जानें।',
    start: 'ब्रेकडाउन रिपोर्ट शुरू करें',
    language: 'भाषा',
    demo: 'नमूना जानकारी भरें',
    empty: 'ब्रेकडाउन की जानकारी भरें या फ़ील्ड के पास माइक्रोफ़ोन दबाएँ। पुष्टि से पहले हम जानकारी जाँचेंगे।',
    fields: ['मौजूदा वाहन', 'बदली वाहन', 'ई-वे बिल नंबर', 'ब्रेकडाउन का स्थान', 'ब्रेकडाउन का कारण', 'बाकी दूरी (किमी)'],
    save: 'जानकारी सहेजें',
    listen: 'बोलें',
    listening: 'सुन रहे हैं…',
    browser: 'ब्राउज़र वॉइस',
    demoMode: 'टेक्स्ट / डेमो मोड',
    confirm: 'जानकारी की पुष्टि करें',
    authorize: 'सिम्युलेटेड अपडेट की अनुमति दें',
    cancel: 'प्रक्रिया रद्द करें',
    simulated: 'यह केवल सिम्युलेशन है। GSTN पर कुछ जमा नहीं होगा।',
    dashboard: 'फ्लीट अवलोकन',
    driver: 'ड्राइवर कार्यक्षेत्र',
    active: 'सक्रिय मामले',
    pending: 'समीक्षा बाकी',
    completed: 'सिम्युलेशन पूरे',
    noCases: 'अभी कोई ब्रेकडाउन मामला नहीं है।',
    report: 'PDF रिपोर्ट डाउनलोड करें',
    result: 'सिम्युलेशन पूरा',
    newWorkflow: 'नई प्रक्रिया शुरू करें',
    review: 'अपनी जानकारी देखें',
    status: 'प्रक्रिया की स्थिति',
    messages: 'बातचीत',
    microphoneDenied: 'माइक्रोफ़ोन उपलब्ध नहीं है। आप टाइप करके जारी रख सकते हैं।',
    saveBeforeConfirm: 'पुष्टि करने से पहले बदलाव सहेजें।',
    saveBeforeAuthorize: 'पुष्टि के बाद जानकारी बदली है। अनुमति देने से पहले दोबारा सहेजें और पुष्टि करें।',
  },
  te: {
    title: 'మీ ప్రయాణం మళ్లీ సరైన దారిలో.',
    subtitle: 'వాహనం ఆగిపోయినప్పుడు తదుపరి స్పష్టమైన చర్య.',
    start: 'బ్రేక్‌డౌన్ నివేదిక ప్రారంభించండి',
    language: 'భాష',
    demo: 'నమూనా వివరాలు నింపండి',
    empty: 'బ్రేక్‌డౌన్ వివరాలు నమోదు చేయండి లేదా ఫీల్డ్ పక్కన ఉన్న మైక్రోఫోన్‌ను ఉపయోగించండి. నిర్ధారణకు ముందు వివరాలను తనిఖీ చేస్తాం.',
    fields: ['ప్రస్తుత వాహనం', 'ప్రత్యామ్నాయ వాహనం', 'ఈ-వే బిల్ నంబర్', 'బ్రేక్‌డౌన్ స్థలం', 'బ్రేక్‌డౌన్ కారణం', 'మిగిలిన దూరం (కి.మీ.)'],
    save: 'వివరాలు సేవ్ చేయండి',
    listen: 'మాట్లాడండి',
    listening: 'వింటున్నాం…',
    browser: 'బ్రౌజర్ వాయిస్',
    demoMode: 'టెక్స్ట్ / డెమో మోడ్',
    confirm: 'వివరాలను నిర్ధారించండి',
    authorize: 'అనుకరణ నవీకరణకు అనుమతించండి',
    cancel: 'ప్రక్రియ రద్దు చేయండి',
    simulated: 'ఇది అనుకరణ మాత్రమే. GSTNకు ఏమీ సమర్పించబడదు.',
    dashboard: 'ఫ్లీట్ అవలోకనం',
    driver: 'డ్రైవర్ వర్క్‌స్పేస్',
    active: 'క్రియాశీల కేసులు',
    pending: 'సమీక్ష కోసం వేచి ఉన్నాయి',
    completed: 'పూర్తయిన అనుకరణలు',
    noCases: 'ఇంకా బ్రేక్‌డౌన్ కేసులు లేవు.',
    report: 'PDF నివేదిక డౌన్‌లోడ్ చేయండి',
    result: 'అనుకరణ పూర్తయింది',
    newWorkflow: 'మరొక ప్రక్రియ ప్రారంభించండి',
    review: 'మీ వివరాలను సమీక్షించండి',
    status: 'ప్రక్రియ స్థితి',
    messages: 'సంభాషణ',
    microphoneDenied: 'మైక్రోఫోన్ అందుబాటులో లేదు. టైప్ చేసి కొనసాగించవచ్చు.',
    saveBeforeConfirm: 'నిర్ధారించే ముందు మీ మార్పులను సేవ్ చేయండి.',
    saveBeforeAuthorize: 'నిర్ధారణ తర్వాత వివరాలు మారాయి. అనుమతించే ముందు మళ్లీ సేవ్ చేసి నిర్ధారించండి.',
  },
} as const

const emptyFields: Fields = {
  existing_vehicle_number: '',
  replacement_vehicle_number: '',
  ewb_number: '',
  location: '',
  breakdown_reason: '',
  remaining_distance_km: '',
}

const demoFields: Fields = {
  existing_vehicle_number: 'TS09 AB 1234',
  replacement_vehicle_number: 'TS08 CD 5678',
  ewb_number: '123456789012',
  location: 'Hyderabad',
  breakdown_reason: 'Tyre damage',
  remaining_distance_km: '40',
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : 'Something went wrong. Please try again.')
  }
  return response.json() as Promise<T>
}

function App() {
  const [language, setLanguage] = useState<Language>('en')
  const [sessionId, setSessionId] = useState('')
  const [caseId, setCaseId] = useState('')
  const [workflowState, setWorkflowState] = useState('')
  const [form, setForm] = useState<Fields>(emptyFields)
  const [savedFields, setSavedFields] = useState<Fields | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [transaction, setTransaction] = useState<{ report_url: string; simulation_reference: string } | null>(null)
  const [validationErrors, setValidationErrors] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [listening, setListening] = useState<FieldKey | null>(null)
  const [tab, setTab] = useState<'driver' | 'fleet'>('driver')
  const [dashboard, setDashboard] = useState<Record<string, unknown> | null>(null)
  const executionKey = useRef<string | null>(null)
  const t = copy[language]
  const formChanged = savedFields !== null && fieldOrder.some((field) => form[field] !== savedFields[field])

  const startWorkflow = async () => {
    setBusy(true)
    setError('')
    executionKey.current = null
    try {
      const session = await api<{ session_id: string }>('/sessions', {
        method: 'POST',
        body: JSON.stringify({ language }),
      })
      const workflow = await api<{ case_id: string; state: string }>('/sessions/' + session.session_id + '/workflows/breakdown', {
        method: 'POST',
        body: JSON.stringify({}),
      })
      setSessionId(session.session_id)
      setCaseId(workflow.case_id)
      setWorkflowState(workflow.state)
      setMessages([{ role: 'assistant', text: t.empty }])
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to start a workflow.')
    } finally {
      setBusy(false)
    }
  }

  const saveDetails = async () => {
    if (!caseId || !sessionId) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      let response: { workflow_state: string; assistant_response: string } | undefined
      for (const field of fieldOrder) {
        const value = form[field].trim()
        if (!value) continue
        response = await api('/sessions/' + sessionId + '/messages', {
          method: 'POST',
          body: JSON.stringify({ text: value, language, input_mode: 'text', case_id: caseId, field }),
        })
      }
      if (!response) {
        setError(t.empty)
        return
      }
      const workflow = await api<Record<string, unknown>>('/workflows/' + caseId)
      const validation = await api<{ valid: boolean; errors: string[] }>('/workflows/' + caseId + '/validate', { method: 'POST' })
      const currentFields = Object.fromEntries(fieldOrder.map((field) => [
        field,
        workflow[field] === null || workflow[field] === undefined ? '' : String(workflow[field]),
      ])) as Fields
      setForm(currentFields)
      setSavedFields(currentFields)
      setWorkflowState(String(workflow.current_state))
      setValidationErrors(validation.errors)
      setMessages((items) => [
        ...items,
        { role: 'driver', text: 'Details added for this breakdown.' },
        { role: 'assistant', text: response!.assistant_response },
      ])
      if (response.workflow_state === 'AWAITING_USER_CONFIRMATION' && validation.valid) setNotice('Review all fields before confirming.')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to save details.')
    } finally {
      setBusy(false)
    }
  }

  const confirmDetails = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await api<{ state: string; assistant_response: string }>('/workflows/' + caseId + '/confirm', {
        method: 'POST',
        body: JSON.stringify({ confirmed: true, confirmed_fields: fieldOrder }),
      })
      setWorkflowState(result.state)
      setMessages((items) => [...items, { role: 'driver', text: 'I confirm these details.' }, { role: 'assistant', text: result.assistant_response }])
      setNotice(t.simulated)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Please check the details.')
    } finally {
      setBusy(false)
    }
  }

  const editDetails = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await api<{ state: string }>('/workflows/' + caseId + '/confirm', {
        method: 'POST',
        body: JSON.stringify({ confirmed: false }),
      })
      setWorkflowState(result.state)
      setNotice('')
      setSavedFields(null)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to edit details.')
    } finally {
      setBusy(false)
    }
  }

  const execute = async () => {
    setBusy(true)
    setError('')
    try {
      executionKey.current ??= crypto.randomUUID()
      const result = await api<{ report_url: string; simulation_reference: string; status: string }>('/workflows/' + caseId + '/execute-simulation', {
        method: 'POST',
        headers: { 'Idempotency-Key': executionKey.current },
        body: JSON.stringify({ action_type: 'PART_B_UPDATE', user_confirmation: true, confirmation_timestamp: new Date().toISOString() }),
      })
      setTransaction(result)
      setWorkflowState('COMPLETED')
      setValidationErrors([])
      setMessages((items) => [...items, { role: 'assistant', text: `${t.result}: ${result.simulation_reference}. SIMULATED — not submitted to GSTN.` }])
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Simulation could not be completed.')
    } finally {
      setBusy(false)
    }
  }

  const cancel = async () => {
    if (!caseId) return
    setBusy(true)
    try {
      await api('/workflows/' + caseId + '/cancel', { method: 'POST' })
      setWorkflowState('CANCELLED')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to cancel the workflow.')
    } finally {
      setBusy(false)
    }
  }

  const startListening = (field: FieldKey) => {
    const browser = window as Window & {
      SpeechRecognition?: new () => SpeechRecognitionLike
      webkitSpeechRecognition?: new () => SpeechRecognitionLike
    }
    const Recognition = browser.SpeechRecognition ?? browser.webkitSpeechRecognition
    if (!Recognition) {
      setError(t.microphoneDenied)
      return
    }
    const recognition = new Recognition()
    recognition.lang = language === 'hi' ? 'hi-IN' : language === 'te' ? 'te-IN' : 'en-IN'
    recognition.interimResults = false
    recognition.onresult = (event) => {
      const transcript = event.results[0]?.[0]?.transcript
      if (transcript) setForm((current) => ({ ...current, [field]: transcript }))
      setListening(null)
    }
    recognition.onerror = () => {
      setListening(null)
      setError(t.microphoneDenied)
    }
    recognition.onend = () => setListening(null)
    setError('')
    setListening(field)
    recognition.start()
  }

  const openDashboard = async () => {
    setTab('fleet')
    setBusy(true)
    setError('')
    try {
      setDashboard(await api('/fleet/dashboard'))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to load fleet overview.')
    } finally {
      setBusy(false)
    }
  }

  const speakLatest = () => {
    const text = [...messages].reverse().find((message) => message.role === 'assistant')?.text
    if (!text || !('speechSynthesis' in window)) return
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = language === 'hi' ? 'hi-IN' : language === 'te' ? 'te-IN' : 'en-IN'
    window.speechSynthesis.speak(utterance)
  }

  const newWorkflow = () => {
    setSessionId('')
    setCaseId('')
    setWorkflowState('')
    setForm(emptyFields)
    setSavedFields(null)
    setMessages([])
    setTransaction(null)
    setValidationErrors([])
    executionKey.current = null
    setNotice('')
    setTab('driver')
  }

  const browserSpeech = 'SpeechRecognition' in window || 'webkitSpeechRecognition' in window

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="RaastaVaani home">
          <span className="brand-mark">र</span>
          <span>Raasta<span className="brand-light">Vaani</span></span>
        </a>
        <nav className="nav-links" aria-label="Main navigation">
          <button className={tab === 'driver' ? 'nav-link active' : 'nav-link'} onClick={() => setTab('driver')}>{t.driver}</button>
          <button className={tab === 'fleet' ? 'nav-link active' : 'nav-link'} onClick={openDashboard}>{t.dashboard}</button>
        </nav>
        <label className="language-control">
          <span>{t.language}</span>
          <select value={language} onChange={(event) => setLanguage(event.target.value as Language)} aria-label={t.language}>
            <option value="en">English</option>
            <option value="hi">हिन्दी</option>
            <option value="te">తెలుగు</option>
          </select>
        </label>
      </header>

      <div className="notice-bar"><span className="status-dot" /> Prototype · Simulated GST workflow · No API key required</div>

      {tab === 'fleet' ? (
        <section className="page-content dashboard-page">
          <p className="eyebrow">OPERATIONS</p>
          <h1>{t.dashboard}</h1>
          <p className="lead">A live view of breakdown workflows from this demo instance.</p>
          <div className="stat-grid">
            {[['total_active_cases', t.active], ['pending_cases', t.pending], ['completed_simulations', t.completed]].map(([key, label]) => (
              <article className="stat-card" key={key}><span>{label}</span><strong>{String(dashboard?.[key] ?? '—')}</strong></article>
            ))}
          </div>
          <article className="panel cases-panel">
            <h2>Recent breakdowns</h2>
            {Array.isArray(dashboard?.recent_breakdowns) && dashboard.recent_breakdowns.length > 0 ? (
              <div className="case-list">{dashboard.recent_breakdowns.map((item) => {
                const row = item as Record<string, string>
                return <div className="case-row" key={row.id}><strong>{row.existing_vehicle_number || 'Vehicle pending'}</strong><span>{row.location || 'Location pending'}</span><span className="pill">{row.current_state}</span></div>
              })}</div>
            ) : <p className="muted">{t.noCases}</p>}
          </article>
        </section>
      ) : (
        <section className="page-content">
          <div className="hero-grid">
            <div className="hero-copy">
              <p className="eyebrow">VOICE-FIRST BREAKDOWN SUPPORT</p>
              <h1>{t.title}</h1>
              <p className="lead">{t.subtitle} Speak or type in Hindi, Telugu or English.</p>
              <div className="provider-label"><span className={browserSpeech ? 'provider-dot ready' : 'provider-dot'} />{browserSpeech ? t.browser : t.demoMode}</div>
              {!browserSpeech && <p className="small-note">Browser speech recognition is unavailable here. Text input remains ready; demo mode is explicit.</p>}
            </div>
            <div className="route-card" aria-hidden="true">
              <div className="route-top"><span className="route-icon">↗</span><span>RAASTAVAANI · ASSIST</span></div>
              <div className="route-line"><span className="route-point start" /><span className="route-dash" /><span className="route-point end" /></div>
              <div className="route-labels"><span>On the road</span><span>Next step, clear</span></div>
              <div className="route-foot"><span className="route-foot-dot" /> Demo workflow ready</div>
            </div>
          </div>

          {!caseId ? (
            <div className="start-card">
              <div><p className="eyebrow">ONE GUIDED WORKFLOW</p><h2>Report a vehicle breakdown</h2><p className="muted">Collect, review and authorize a simulated vehicle update.</p></div>
              <button className="primary-button" disabled={busy} onClick={startWorkflow}>{busy ? 'Starting…' : t.start}<span aria-hidden="true">→</span></button>
            </div>
          ) : transaction ? (
            <div className="result-card">
              <div className="result-icon">✓</div><p className="eyebrow">SIMULATION COMPLETE</p><h2>{t.result}</h2>
              <p className="muted">Reference <strong>{transaction.simulation_reference}</strong></p>
              <p className="warning-note">{t.simulated}</p>
              <div className="result-actions">
                <a className="primary-button" href={transaction.report_url} download>↓ {t.report}</a>
                <button className="secondary-button" onClick={newWorkflow}>{t.newWorkflow}</button>
              </div>
            </div>
          ) : (
            <div className="workspace-grid">
              <section className="panel details-panel">
                <div className="panel-heading"><div><p className="eyebrow">BREAKDOWN CASE</p><h2>{t.review}</h2></div><span className="state-pill">{workflowState.replaceAll('_', ' ')}</span></div>
                <div className="field-grid">
                  {fieldOrder.map((field, index) => (
                    <label className="field" key={field}>
                      <span>{t.fields[index]}</span>
                      <div className="input-row">
                        {field === 'breakdown_reason' ? (
                          <select value={form[field]} onChange={(event) => setForm({ ...form, [field]: event.target.value })}>
                            <option value="">Select a reason</option><option>Mechanical failure</option><option>Accident</option><option>Tyre damage</option><option>Engine issue</option><option>Traffic delay</option><option>Natural calamity</option><option>Other</option>
                          </select>
                        ) : <input value={form[field]} onChange={(event) => setForm({ ...form, [field]: event.target.value })} placeholder={field === 'remaining_distance_km' ? 'e.g. 40' : 'Enter or speak'} inputMode={field === 'ewb_number' || field === 'remaining_distance_km' ? 'numeric' : 'text'} />}
                        {field !== 'breakdown_reason' && <button className={listening === field ? 'mic-button listening' : 'mic-button'} onClick={() => startListening(field)} aria-label={`${t.listen}: ${t.fields[index]}`} title={listening === field ? t.listening : t.listen}>⌁</button>}
                      </div>
                    </label>
                  ))}
                </div>
                <div className="form-actions">
                  <button className="text-button" onClick={() => setForm(demoFields)}>{t.demo}</button>
                  <button className="primary-button" disabled={busy} onClick={saveDetails}>{busy ? 'Saving…' : t.save}<span aria-hidden="true">→</span></button>
                </div>
                {validationErrors.length > 0 && <p className="error-message" role="alert">{validationErrors.join('. ')}</p>}
                {workflowState === 'AWAITING_USER_CONFIRMATION' && validationErrors.length === 0 && <div className="confirmation-box">
                  <p>{formChanged ? t.saveBeforeConfirm : t.simulated}</p>
                  <div className="confirmation-actions"><button className="text-button" disabled={busy} onClick={editDetails}>Edit details</button>{!formChanged && <button className="primary-button" disabled={busy} onClick={confirmDetails}>{t.confirm}</button>}</div>
                </div>}
                {workflowState === 'READY_FOR_SIMULATION' && <div className="confirmation-box">
                  <p>{formChanged ? t.saveBeforeAuthorize : t.simulated}</p>
                  {!formChanged && <button className="primary-button" disabled={busy} onClick={execute}>{t.authorize}</button>}
                </div>}
                {workflowState !== 'COMPLETED' && workflowState !== 'CANCELLED' && <button className="cancel-button" disabled={busy} onClick={cancel}>{t.cancel}</button>}
              </section>

              <aside className="panel conversation-panel">
                <div className="panel-heading"><div><p className="eyebrow">SESSION</p><h2>{t.messages}</h2></div><button className="speak-button" onClick={speakLatest} disabled={!messages.some((message) => message.role === 'assistant') || !('speechSynthesis' in window)}>▶ Play</button></div>
                <div className="conversation-list">
                  {messages.length === 0 ? <p className="muted">Your saved details and assistant guidance will appear here.</p> : messages.map((message, index) => (
                    <div className={`bubble ${message.role}`} key={`${index}-${message.text}`}><span>{message.role === 'driver' ? 'You' : 'RaastaVaani'}</span><p>{message.text}</p></div>
                  ))}
                  {notice && <p className="inline-notice">{notice}</p>}
                  {error && <p className="error-message" role="alert">{error}</p>}
                </div>
                <div className="conversation-footer"><span className="lock-mark">●</span> You review and authorize every action.</div>
              </aside>
            </div>
          )}
          {workflowState === 'CANCELLED' && <div className="start-card restart-card"><div><p className="eyebrow">WORKFLOW CANCELLED</p><h2>Start a new breakdown report</h2></div><button className="primary-button" onClick={newWorkflow}>{t.newWorkflow}<span aria-hidden="true">→</span></button></div>}
        </section>
      )}
      <footer className="footer"><span>RaastaVaani</span><span>Prototype only · No live GSTN integration</span></footer>
    </main>
  )
}

interface SpeechRecognitionLike {
  lang: string
  interimResults: boolean
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
  start(): void
}

export default App
