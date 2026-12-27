/** Shapes of the data the backend sends. */

export type AgentState = 'LISTENING' | 'THINKING' | 'SPEAKING' | 'PAUSED'

export type SystemSnapshot = {
  cpu_percent: number
  memory_percent: number
  memory_used_gb: number
  memory_total_gb: number
  battery_percent: number | null
  battery_plugged: boolean | null
  provider: {
    provider: string
    model: string
    status: 'ready' | 'available' | 'quota_exceeded' | 'error'
    request_count: number
    total_tokens: number
    last_latency_ms: number | null
    last_error_message: string | null
  }
  agent_state: AgentState
  voice_reply_enabled: boolean
}

export type Conversation = {
  id: number
  started_at: string
  ended_at: string | null
  summary: string
  message_count: number
  title: string
  is_active: boolean
  excerpt?: string
}

export type StoredMessage = {
  id: number
  role: 'user' | 'assistant' | 'system'
  content: string
  tool_calls: Array<{ name?: string; kind?: string }> | null
  created_at: string
}

export type ScheduledJob = {
  id: string
  kind: string
  title: string
  payload: Record<string, unknown>
  run_at_utc: string
  timezone: string
  status: 'scheduled' | 'running' | 'completed' | 'failed' | 'cancelled'
  last_error: string
}

export type ClockAlarm = { label: string; time?: string; enabled?: boolean | null; repeat?: string }

export type LongTask = {
  id: string
  kind: string
  title: string
  objective: string
  status:
    'queued' | 'running' | 'waiting_for_user' | 'paused' | 'completed' | 'failed' | 'cancelled'
  cancel_requested: boolean
  pending_question_id: string | null
  pending_question: string
  output_summary: string
  last_error: string
  created_at: string
  progress?: { measurable: boolean; completed: number; total: number; percent: number | null }
  steps?: Array<{ id: string; title: string; status: string; summary: string }>
}

export type MemoryCategory = 'identity' | 'preference' | 'project' | 'note'

export type MemoryFact = {
  id: number
  category: MemoryCategory
  key: string
  value: string
  priority: number
}

export type Personalization = {
  proactive_enabled: boolean
  quiet_start: string
  quiet_end: string
  proactive_frequency: 'low' | 'daily' | 'high'
  proactive_topics: string[]
}

export type ProviderKind = 'llm' | 'stt' | 'tts'

export type ProviderOption = {
  id: string
  label: string
  description: string
  status:
    'ready' | 'missing_config' | 'missing_dependency' | 'service_unavailable' | 'model_missing'
  detail: string
  can_select: boolean
  selected: boolean
  active: boolean
}

export type ProviderSettings = {
  configured: Record<ProviderKind, string>
  active: Record<ProviderKind, string>
  credentials: {
    gemini_api_key: { configured: boolean }
    spotify: { configured: boolean; connected: boolean; detail: string; redirect_uri: string }
    google_workspace: {
      configured: boolean
      credentials_ready: boolean
      calendar_connected: boolean
      gmail_connected: boolean
    }
  }
  gemini_models: { primary: string; fallbacks: string[]; active: string }
  gemini_live_models: {
    primary: string
    fallbacks: string[]
    available: string[]
    auto_fallback: boolean
  }
  alarm: { sound_enabled: boolean; snooze_minutes: number }
  groups: Record<ProviderKind, ProviderOption[]>
}

export type Language = 'tr' | 'en'

export type GeneralSettings = {
  language: Language
  default_location: string
  /** ISO code, or empty while the region of Windows is used. */
  default_country: string
  /** Latitude and longitude, separated by a comma. */
  default_coordinates: string
  ollama_model: string
  ollama_base_url: string
  windows_voice: string
  onboarding_completed: boolean
  clipboard_history_enabled: boolean
  screen_control_enabled: boolean
  update_check_enabled: boolean
  /** Names of programs and pages Hoolo must not look at, separated by commas. */
  private_apps: string
  speaking_style: 'friendly' | 'formal' | 'playful'
  spotify_client_id: string
  google_client_file: string
}

export type Voice = { id: string; name: string; language: string }
export type SpeechModel = {
  language: Language
  size_mb: number
  installed: boolean
  downloading: boolean
}

export type ToolRisk =
  'read' | 'open' | 'write' | 'delete' | 'external_read' | 'external_send' | 'screen_capture'

export type SecuritySettings = {
  screen_capture_policy: 'ask' | 'deny'
  approval_required_for: ToolRisk[]
  tools: Array<{ name: string; risks: ToolRisk[]; enabled: boolean }>
}

export type ToolApproval = {
  request_id: string
  tool_name: string
  risk: ToolRisk
  summary: string
  timeout_seconds: number
}

export type ToolExecution = { execution_id: string; name: string; risk: ToolRisk }

export type Note = {
  id: number
  kind: 'note' | 'todo'
  title: string
  content: string
  done: boolean
  pinned: boolean
  due_on: string | null
  updated_at: string
}

export type Word = {
  id: number
  term: string
  /** Two letters, or empty when unknown. */
  language: string
  meaning: string
  part_of_speech: string
  phonetic: string
  sentence: string
  translation: string
  source: string
  /** How often it was known in a row. */
  stage: number
  /** The day it is asked next; null when it is learned. */
  due_on: string | null
  created_at: string
  updated_at: string
}

export type Focus = {
  phase: 'idle' | 'focus' | 'break'
  goal: string
  minutes: number
  break_minutes: number
  round: number
  rounds: number
  started_at: string | null
  ends_at: string | null
}

export type Weather = {
  temperature: number | null
  feels_like: number | null
  sky: string
  /** The kind of weather, see `sky.ts`. */
  code: number | null
  days: Array<{
    date: string
    low: number | null
    high: number | null
    rain: number
    code: number | null
  }>
}

export type Recording = {
  id: string
  note_id: number
  title: string
  state: 'recording' | 'finishing' | 'done'
  seconds: number
  /** What went wrong, for the user; empty when everything worked. */
  problem: string
}

/** A task Hoolo does by itself in another program. */
export type ScreenControl = {
  id: string
  goal: string
  program: string
  state: 'working' | 'asking' | 'done' | 'stopped' | 'failed'
  step: number
  note: string
}

export type CalendarEvent = { title: string; start: string; all_day: boolean }

export type Track = {
  key: string
  title: string
  artist: string
  app: string
  playing: boolean
  can_next: boolean
  can_previous: boolean
  picture?: string | null
}

export type Trigger =
  | { kind: 'schedule'; time: string; days: number[] }
  | { kind: 'once'; at: string }
  | { kind: 'interval'; minutes: number }
  | { kind: 'battery'; below: number }
  | { kind: 'app'; name: string }
  | { kind: 'folder'; path: string; extensions: string[] }
  | { kind: 'startup' }
  | { kind: 'alarm' }
  | { kind: 'manual' }

export type BriefingItem = 'greeting' | 'time' | 'weather' | 'calendar' | 'gmail' | 'todos' | 'news'

export type Step =
  | { kind: 'briefing'; items: BriefingItem[] }
  | { kind: 'say'; text: string }
  | { kind: 'notify'; text: string }
  | { kind: 'open_app'; name: string }
  | { kind: 'open_url'; url: string }
  | { kind: 'volume'; level: number }
  | { kind: 'brightness'; level: number }
  | { kind: 'media'; action: 'play_pause' | 'next' | 'previous' | 'stop' }
  | { kind: 'layout'; name: string }
  | { kind: 'windows'; action: 'tile' | 'minimize_all' }
  | { kind: 'tidy'; folder: string; by: 'type' | 'month' }
  | { kind: 'power'; action: 'lock' | 'sleep' | 'shutdown' | 'restart' }
  | { kind: 'ask'; prompt: string }
  | { kind: 'wait'; seconds: number }

export type AutomationDraft = { title: string; trigger: Trigger; steps: Step[]; enabled: boolean }

export type Automation = AutomationDraft & {
  id: string
  trigger_text: string
  step_texts: string[]
  next_run_at: string | null
  last_run_at: string | null
}

export type AutomationRun = {
  id: string
  automation_id: string
  title: string
  reason: string
  status: 'running' | 'completed' | 'failed' | 'cancelled' | 'missed' | 'interrupted'
  started_at: string
  finished_at: string | null
  results: Array<{ step: string; ok: boolean; message: string }>
}

export type ClipboardEntry = { id: number; text: string; copied_at: string }

export type FileOperation = {
  id: number
  kind: string
  title: string
  files: number
  created_at: string
  undone_at: string | null
}

export type ComputerStatus = {
  volume: { level: number; muted: boolean } | null
  brightness: number | null
  layouts: Array<{ name: string; windows?: number }>
  file_operations: FileOperation[]
  clipboard_history: boolean
}

export type DiskReport = {
  total: number
  free: number
  percent: number
  folders: Array<{ name: string; path: string; size: number; complete: boolean }>
  temporary: number
}

export type PerformanceReport = {
  programs: Array<{ name: string; cpu: number; memory: number; processes: number }>
  startup: Array<{ name: string; scope: 'user' | 'computer' }>
}

export type LiveState =
  | 'IDLE'
  | 'CONNECTING'
  | 'LISTENING'
  | 'RESPONDING'
  | 'INTERRUPTED'
  | 'TOOL_RUNNING'
  | 'RECONNECTING'
  | 'PAUSED'
  | 'ERROR'

export type LiveProvision = {
  request_id: string
  token: string
  model: string
  label: string
  config: Record<string, unknown>
}
