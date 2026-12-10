import { type KeyboardEvent as ReactKeyboardEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ErrorBoundary } from '@/components/error-boundary';
import { Toaster } from '@/components/ui/toaster';
import { TooltipProvider } from '@/components/ui/tooltip';
import NotFound from '@/pages/not-found';
import { Route, Switch, useLocation, Router as WouterRouter } from 'wouter';
import { Archive, ArrowUp, Check, ChevronDown, CircleHelp, Copy, Laptop, Menu, MessageSquareText, Moon, Pencil, Pin, Plus, Search, Settings2, Sun, Trash2, X, RotateCcw, Square, Wifi, WifiOff } from 'lucide-react';

type Mode = string;
type Message = { id: string; role: 'user' | 'assistant'; content: string; createdAt: number; images?: string[] };
type Conversation = { id: string; title: string; createdAt: number; updatedAt: number; mode: Mode; messages: Message[]; pinned?: boolean; archived?: boolean };
type Theme = 'dark' | 'light' | 'system';
type ModelRegistry = { models: string[]; modes: string[]; connected: boolean; defaultModel: string | null; transport: 'account' | 'gateway' };

const STORAGE_KEY = 'orahai-conversations-v1';
const ACTIVE_KEY = 'orahai-active';
const queryClient = new QueryClient();
const API_TRANSPORT = import.meta.env.VITE_ORAHAI_TRANSPORT === 'account' ? 'account' : 'gateway';
const API_BASE = (import.meta.env.VITE_ORAHAI_API_BASE || (API_TRANSPORT === 'account' ? '/account' : '/api/orahai')).replace(/\/+$/, '');
const makeId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;
const firstText = (value: unknown, fallback: string) => typeof value === 'string' && value.trim() ? value.trim() : fallback;
const timestamp = (value: unknown) => typeof value === 'number' ? value : typeof value === 'string' && !Number.isNaN(Date.parse(value)) ? Date.parse(value) : Date.now();

function renderLinks(content: string): ReactNode {
  return content.split(/(https?:\/\/[^\s<>"']+)/gi).map((part, index) => {
    if (index % 2 === 0) return part;
    const url = part.replace(/[.,;!?\])]+$/, '');
    return <span key={index}><a href={url} target="_blank" rel="noopener noreferrer" style={{color: 'inherit', textDecoration: 'underline', overflowWrap: 'anywhere'}}>{url}</a>{part.slice(url.length)}</span>;
  });
}

function normalizeModelRegistry(data: any): ModelRegistry {
  if (!data || typeof data !== 'object' || !Array.isArray(data.models)) {
    throw new Error('The OrahAI model registry returned an unexpected response.');
  }

  if (Array.isArray(data.installed)) {
    const modes = data.models.filter((value: unknown): value is string => typeof value === 'string');
    const models = data.installed.filter((value: unknown): value is string => typeof value === 'string');
    const options = [...modes, ...models];
    const preferred = modes.includes('auto') ? 'auto' : models[0] ?? null;
    return {
      models,
      modes,
      connected: Boolean(data.local) && options.length > 0,
      defaultModel: preferred,
      transport: 'account',
    };
  }

  if (typeof data.connected !== 'boolean') {
    throw new Error('The OrahAI gateway did not confirm its connection status.');
  }
  const models = data.models.filter((value: unknown): value is string => typeof value === 'string');
  const requestedDefault = typeof data.defaultModel === 'string' ? data.defaultModel : null;
  const defaultModel = requestedDefault && models.includes(requestedDefault)
    ? requestedDefault
    : models.includes('orahai-auto:latest')
      ? 'orahai-auto:latest'
      : models[0] ?? null;
  return {
    models,
    modes: [],
    connected: data.connected && models.length > 0,
    defaultModel,
    transport: 'gateway',
  };
}

async function fetchModelRegistry(signal?: AbortSignal): Promise<ModelRegistry> {
  const response = await fetch(`${API_BASE}/models`, {
    signal,
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) {
    let detail = `OrahAI model discovery failed (${response.status}).`;
    try {
      const payload = await response.json();
      if (typeof payload.error === 'string') detail = payload.error;
    } catch { /* The gateway may return a non-JSON error. */ }
    throw new Error(detail);
  }
  return normalizeModelRegistry(await response.json());
}

function normalizeMessage(raw: any): Message | null {
  if (!raw || typeof raw !== 'object') return null;
  const role = raw.role === 'assistant' || raw.role === 'model' ? 'assistant' : raw.role === 'user' ? 'user' : null;
  const content = typeof raw.content === 'string' ? raw.content : typeof raw.text === 'string' ? raw.text : '';
  if (!role || !content) return null;
  const images = Array.isArray(raw.images)
    ? raw.images.filter((image: unknown): image is string => typeof image === 'string' && /^data:image\/(?:jpeg|png|webp);base64,/i.test(image))
    : undefined;
  return { id: firstText(raw.id, makeId()), role, content, createdAt: timestamp(raw.createdAt ?? raw.timestamp ?? raw.time), ...(images?.length ? { images } : {}) };
}
function normalizeConversation(raw: any): Conversation | null {
  if (!raw || typeof raw !== 'object') return null;
  const rawMessages = Array.isArray(raw.messages) ? raw.messages : Array.isArray(raw.history) ? raw.history : [];
  const messages = rawMessages.map(normalizeMessage).filter(Boolean) as Message[];
  const id = firstText(raw.id ?? raw.uuid, makeId());
  return {
    id,
    title: firstText(raw.title ?? raw.name, messages.find((message) => message.role === 'user')?.content.slice(0, 56) || 'Restored conversation'),
    createdAt: timestamp(raw.createdAt ?? raw.created_at),
    updatedAt: timestamp(raw.updatedAt ?? raw.updated_at ?? raw.createdAt),
    mode: typeof raw.mode === 'string' ? raw.mode : '',
    messages,
    pinned: Boolean(raw.pinned),
    archived: Boolean(raw.archived),
  };
}
function parseStored(value: string | null): Conversation[] {
  if (!value) return [];
  try {
    const data = JSON.parse(value);
    const list = Array.isArray(data) ? data : Array.isArray(data?.conversations) ? data.conversations : Array.isArray(data?.chats) ? data.chats : [];
    return list.map(normalizeConversation).filter(Boolean) as Conversation[];
  } catch { return []; }
}
function getLegacyConversations(): Conversation[] {
  const merged = new Map<string, Conversation>();
  [STORAGE_KEY, 'kindred-conversations-v1', 'orah-chats'].forEach((key) => {
    parseStored(localStorage.getItem(key)).forEach((item) => {
      const previous = merged.get(item.id);
      if (!previous || previous.messages.length < item.messages.length) merged.set(item.id, item);
    });
  });
  return [...merged.values()];
}

function Home() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [draft, setDraft] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [phase, setPhase] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [storageReady, setStorageReady] = useState(false);
  const [storageError, setStorageError] = useState('');
  const [registry, setRegistry] = useState<ModelRegistry | null>(null);
  const [registryError, setRegistryError] = useState('');
  const [registryLoading, setRegistryLoading] = useState(true);
  const [theme, setTheme] = useState<Theme>('dark');
  const [showArchived, setShowArchived] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const endRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const createConversationRef = useRef<() => void>(() => {});

  useEffect(() => {
    try {
      const initial = getLegacyConversations();
      setConversations(initial);
      const preferredActive = localStorage.getItem(ACTIVE_KEY) || localStorage.getItem('orah-active');
      setActiveId(preferredActive && initial.some((item) => item.id === preferredActive) ? preferredActive : null);
      const savedTheme = localStorage.getItem('orahai-theme');
      if (savedTheme === 'dark' || savedTheme === 'light' || savedTheme === 'system') setTheme(savedTheme);
    } catch {
      setStorageError('Browser storage is unavailable. Conversations will not survive a refresh.');
    } finally {
      setStorageReady(true);
    }
  }, []);
  useEffect(() => {
    if (!storageReady) return;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations));
      if (activeId) localStorage.setItem(ACTIVE_KEY, activeId);
      else localStorage.removeItem(ACTIVE_KEY);
    } catch {
      setStorageError('Could not save conversations in this browser. Free space or enable site storage to keep them.');
    }
  }, [conversations, activeId, storageReady]);
  useEffect(() => {
    const root = document.documentElement;
    const isDark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
    root.classList.toggle('dark', isDark);
    root.dataset.theme = theme;
    try { localStorage.setItem('orahai-theme', theme); } catch { /* Theme still applies for this session. */ }
  }, [theme]);
  useEffect(() => {
    if (theme !== 'system') return;
    const preference = window.matchMedia('(prefers-color-scheme: dark)');
    const applyPreference = () => document.documentElement.classList.toggle('dark', preference.matches);
    preference.addEventListener('change', applyPreference);
    return () => preference.removeEventListener('change', applyPreference);
  }, [theme]);
  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    window.addEventListener('online', sync);
    window.addEventListener('offline', sync);
    return () => { window.removeEventListener('online', sync); window.removeEventListener('offline', sync); };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    fetchModelRegistry(controller.signal)
      .then((data) => {
        setRegistry(data);
        setRegistryError('');
      })
      .catch((caught) => { if (caught.name !== 'AbortError') setRegistryError(caught.message || 'Could not reach the local model registry.'); })
      .finally(() => setRegistryLoading(false));
    return () => controller.abort();
  }, []);

  const active = conversations.find((item) => item.id === activeId) ?? null;
  const sorted = useMemo(() => [...conversations].filter((item) => showArchived ? item.archived : !item.archived).sort((a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned)) || b.updatedAt - a.updatedAt), [conversations, showArchived]);
  const filtered = sorted.filter((item) => item.title.toLowerCase().includes(query.toLowerCase()));
  const modeOptions = registry?.modes ?? [];
  const installedModels = registry?.models ?? [];
  const availableOptions = [...modeOptions, ...installedModels];
  const defaultSelection = registry?.defaultModel && availableOptions.includes(registry.defaultModel)
    ? registry.defaultModel
    : modeOptions[0] ?? installedModels[0] ?? '';
  const installedCount = installedModels.length;

  useEffect(() => {
    if (!registry) return;
    const available = new Set(availableOptions);
    setConversations((previous) => previous.map((item) => available.has(item.mode) ? item : { ...item, mode: defaultSelection }));
  }, [registry]);

  useEffect(() => {
    if (active?.messages.length) endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [active?.messages.length, active?.messages.at(-1)?.content]);
  const createConversation = () => {
    const now = Date.now();
    const item: Conversation = { id: makeId(), title: 'New chat', createdAt: now, updatedAt: now, mode: defaultSelection, messages: [] };
    setConversations((previous) => [item, ...previous]);
    setActiveId(item.id);
    setError('');
    setDraft('');
    setSidebarOpen(false);
    window.setTimeout(() => textareaRef.current?.focus(), 50);
  };
  createConversationRef.current = createConversation;
  useEffect(() => {
    const onShortcut = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); createConversationRef.current(); }
    };
    window.addEventListener('keydown', onShortcut);
    return () => window.removeEventListener('keydown', onShortcut);
  }, []);
  const updateConversation = (id: string, updater: (conversation: Conversation) => Conversation) => setConversations((previous) => previous.map((conversation) => conversation.id === id ? updater(conversation) : conversation));
  const streamReply = async (conversationId: string, history: Message[], userText: string, retry = false, explicitSelection?: string) => {
    const conversation = conversations.find((item) => item.id === conversationId);
    const selection = explicitSelection ?? conversation?.mode ?? defaultSelection;
    const selectedModel = API_TRANSPORT === 'account'
      ? installedModels.includes(selection) ? selection : 'auto'
      : installedModels.includes(selection) ? selection : defaultSelection;
    const selectedMode = modeOptions.includes(selection) ? selection : 'auto';
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError('');
    setPhase('');
    const assistantId = makeId();
    const now = Date.now();
    updateConversation(conversationId, (item) => ({
      ...item, updatedAt: now,
      messages: retry
        ? [...item.messages.slice(0, item.messages.findIndex((message) => message.id === history.at(-1)?.id) + 1), { id: assistantId, role: 'assistant', content: '', createdAt: now }]
        : [...item.messages, { id: assistantId, role: 'assistant', content: '', createdAt: now }],
    }));
    const contextMessages = retry ? history.slice(0, -1) : history;
    const validHistory = contextMessages.filter((message) => (message.role === 'user' || message.role === 'assistant') && typeof message.content === 'string' && message.content.trim().length > 0).map(({ role, content }) => ({ role, content }));
    const requestHistory = API_TRANSPORT === 'account' ? validHistory.slice(-8).map(({ role, content }) => ({ role, content: content.slice(0, 2000) })) : validHistory;
    try {
      const requestBody = API_TRANSPORT === 'account'
        ? { message: userText, mode: selectedMode, model: selectedModel, images: [], history: requestHistory, continuous: false }
        : { model: selectedModel, messages: [...requestHistory, { role: 'user' as const, content: userText }] };
      const response = await fetch(`${API_BASE}/chat-stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' },
        body: JSON.stringify(requestBody),
        signal: controller.signal,
      });
      if (!response.ok) {
        let detail = `The request could not be completed (${response.status}).`;
        try { const payload = await response.json(); if (typeof payload.error === 'string') detail = payload.error; } catch { /* Server response may not be JSON. */ }
        throw new Error(detail);
      }
      if (!response.body) throw new Error('The local response stream is unavailable. Try again.');
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let complete = false;
      let receivedDone = false;
      const consume = (line: string) => {
        const trimmed = line.trim();
        if (!trimmed) return;
        let event: { delta?: string; phase?: string; error?: string; done?: boolean };
        try { event = JSON.parse(trimmed); } catch { return; }
        if (event.error) throw new Error(event.error);
        if (event.phase) setPhase(event.phase);
        if (typeof event.delta === 'string' && event.delta) updateConversation(conversationId, (item) => ({
          ...item, updatedAt: Date.now(), messages: item.messages.map((message) => message.id === assistantId ? { ...message, content: message.content + event.delta } : message),
        }));
        if (event.done) { receivedDone = true; complete = true; }
      };
      while (!complete) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() ?? '';
        for (const line of lines) consume(line);
        if (done) {
          if (buffer.trim()) consume(buffer);
          if (!receivedDone) throw new Error('The local model stream ended before it reported completion.');
          complete = true;
        }
      }
    } catch (caught) {
      if ((caught as Error).name === 'AbortError') setError('Response stopped. You can retry the last message.');
      else setError((caught as Error).message || 'The local model could not complete this response.');
    } finally {
      abortRef.current = null;
      setLoading(false);
      setPhase('');
    }
  };
  const send = async (override?: string) => {
    const text = (override ?? draft).trim();
    if (!text || loading) return;
    if (!registry?.connected) {
      setError(registryError || 'The OrahAI API has not confirmed an available model service.');
      return;
    }
    if (!modeOptions.length && !installedModels.length) {
      setError(registryError || 'OrahAI returned no selectable models. Check the gateway and try again.');
      return;
    }
    let current = active;
    let id = activeId;
    if (!id || !current) {
      // Create the first chat and user turn together to avoid state races.
      const now = Date.now();
      const fresh: Conversation = { id: makeId(), title: text.slice(0, 54), createdAt: now, updatedAt: now, mode: defaultSelection, messages: [] };
      id = fresh.id;
      current = fresh;
      setConversations((previous) => [fresh, ...previous.filter((item) => item.title !== 'New chat' || item.messages.length)]);
      setActiveId(id);
    }
    const conversationId = id as string;
    const activeConversation = current as Conversation;
    const existingMessages = activeConversation.messages;
    const title = activeConversation.messages.length === 0 ? (text.length > 54 ? `${text.slice(0, 51).trimEnd()}…` : text) : activeConversation.title;
    updateConversation(conversationId, (item) => ({ ...item, title, updatedAt: Date.now(), messages: [...item.messages, { id: makeId(), role: 'user', content: text, createdAt: Date.now() }] }));
    setDraft('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
    await streamReply(conversationId, existingMessages, text, false, activeConversation.mode);
  };
  const retryLast = () => {
    if (!active || loading) return;
    const lastUser = [...active.messages].reverse().find((message) => message.role === 'user');
    if (!lastUser) return;
    const history = active.messages.slice(0, active.messages.findIndex((message) => message.id === lastUser.id) + 1);
    void streamReply(active.id, history, lastUser.content, true, active.mode);
  };
  const deleteConversation = (conversation: Conversation) => {
    if (!window.confirm(`Delete “${conversation.title}” from this device? This cannot be undone.`)) return;
    if (activeId === conversation.id) {
      abortRef.current?.abort();
      setError('');
    }
    setConversations((previous) => previous.filter((item) => item.id !== conversation.id));
    if (activeId === conversation.id) setActiveId(null);
    if (editingId === conversation.id) setEditingId(null);
  };
  const saveRename = (id: string) => {
    const value = editTitle.trim();
    if (value) updateConversation(id, (item) => ({ ...item, title: value, updatedAt: Date.now() }));
    setEditingId(null);
  };
  const copyAnswer = async (message: Message) => {
    try { await navigator.clipboard.writeText(message.content); setCopiedId(message.id); window.setTimeout(() => setCopiedId(null), 1500); }
    catch { setError('Could not copy to clipboard. Check browser permissions.'); }
  };
  const handleKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void send(); }
  };
  const changeMode = (selection: string) => { if (activeId) updateConversation(activeId, (item) => ({ ...item, mode: selection, updatedAt: Date.now() })); };

  return (
    <main className="workspace" data-testid="chat-workspace">
      {sidebarOpen && <button className="mobile-scrim" aria-label="Close conversation sidebar" onClick={() => setSidebarOpen(false)} data-testid="button-close-sidebar" />}
      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`} aria-label="Conversation history">
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true"><span /></div>
          <span className="brand-name">orah<span>ai</span></span>
          <span className="brand-private">PRIVATE</span>
          <button className="icon-button sidebar-close" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} data-testid="button-sidebar-close"><X size={17} /></button>
        </div>
        <button className="new-chat-button" onClick={createConversation} data-testid="button-new-chat"><Plus size={16} /><span>New chat</span><kbd>⌘ K</kbd></button>
        <label className="search-field"><Search size={15} aria-hidden="true" /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search chats" aria-label="Search conversations" data-testid="input-search-conversations" />{query && <button type="button" className="search-clear" aria-label="Clear search" onClick={() => setQuery('')} data-testid="button-clear-search"><X size={13} /></button>}</label>
        <div className="history-heading"><span>{showArchived ? 'Archived' : 'Your chats'}</span><span className="history-count">{filtered.length}</span></div>
        <div className="conversation-list" data-testid="list-conversations">
          {!storageReady ? <div className="history-skeleton" data-testid="status-history-loading"><i /><i /><i /></div> :
            filtered.length ? filtered.map((conversation) => (
              <div className={`conversation-row ${conversation.id === activeId ? 'conversation-active' : ''}`} key={conversation.id} data-testid={`conversation-row-${conversation.id}`}>
                {editingId === conversation.id ? <form className="rename-form" onSubmit={(event) => { event.preventDefault(); saveRename(conversation.id); }}>
                  <input autoFocus value={editTitle} onChange={(event) => setEditTitle(event.target.value)} aria-label="Chat title" data-testid={`input-rename-${conversation.id}`} onKeyDown={(event) => { if (event.key === 'Escape') setEditingId(null); }} />
                  <button type="submit" aria-label="Save title" data-testid={`button-save-rename-${conversation.id}`}><Check size={14} /></button><button type="button" aria-label="Cancel rename" onClick={() => setEditingId(null)} data-testid={`button-cancel-rename-${conversation.id}`}><X size={14} /></button>
                </form> : <>
                  <button className="conversation-select" onClick={() => { setActiveId(conversation.id); setError(''); setSidebarOpen(false); }} data-testid={`button-select-conversation-${conversation.id}`}>
                    {conversation.pinned ? <Pin size={14} className="row-chat-icon pinned-icon" /> : <MessageSquareText size={15} className="row-chat-icon" />}
                    <span className="conversation-title">{conversation.title}</span>
                  </button>
                  <div className="row-actions">
                    <button className="row-action" aria-label={`Rename ${conversation.title}`} title="Rename" onClick={() => { setEditingId(conversation.id); setEditTitle(conversation.title); }} data-testid={`button-rename-${conversation.id}`}><Pencil size={13} /></button>
                    <button className="row-action" aria-label={conversation.pinned ? 'Unpin chat' : 'Pin chat'} title={conversation.pinned ? 'Unpin' : 'Pin'} onClick={() => updateConversation(conversation.id, (item) => ({ ...item, pinned: !item.pinned }))} data-testid={`button-pin-${conversation.id}`}><Pin size={13} /></button>
                    <button className="row-action" aria-label={conversation.archived ? 'Restore chat' : 'Archive chat'} title={conversation.archived ? 'Restore' : 'Archive'} onClick={() => { const archiving = !conversation.archived; updateConversation(conversation.id, (item) => ({ ...item, archived: archiving })); if (archiving && activeId === conversation.id) setActiveId(null); }} data-testid={`button-archive-${conversation.id}`}><Archive size={13} /></button>
                    <button className="row-action danger-action" aria-label={`Delete ${conversation.title}`} title="Delete" onClick={() => deleteConversation(conversation)} data-testid={`button-delete-${conversation.id}`}><Trash2 size={13} /></button>
                  </div>
                </>}
              </div>
            )) : <div className="history-empty" data-testid="status-history-empty"><span>{query ? 'No chats found' : showArchived ? 'Nothing archived yet' : 'Your local history is clear'}</span><small>{query ? 'Try another phrase.' : 'Conversations stay on this device.'}</small></div>}
        </div>
        <div className="sidebar-tools">
          <button className={`utility-link ${showArchived ? 'utility-active' : ''}`} onClick={() => setShowArchived(!showArchived)} data-testid="button-toggle-archive"><Archive size={15} /><span>{showArchived ? 'Back to chats' : 'Archived chats'}</span></button>
          <button className="utility-link" onClick={() => setSettingsOpen(!settingsOpen)} aria-expanded={settingsOpen} data-testid="button-open-settings"><Settings2 size={15} /><span>Appearance</span><ChevronDown size={13} className={settingsOpen ? 'chevron-open' : ''} /></button>
          {settingsOpen && <div className="theme-options" role="group" aria-label="Theme">
            {(['dark', 'light', 'system'] as Theme[]).map((option) => <button key={option} onClick={() => setTheme(option)} className={theme === option ? 'theme-selected' : ''} aria-pressed={theme === option} data-testid={`button-theme-${option}`}>{option === 'dark' ? <Moon size={14} /> : option === 'light' ? <Sun size={14} /> : <Laptop size={14} />}<span>{option[0].toUpperCase() + option.slice(1)}</span>{theme === option && <Check size={13} />}</button>)}
          </div>}
        </div>
        <div className="sidebar-foot">
          <span className={`status-indicator ${online && registry?.connected ? 'is-ready' : ''}`} />
          <span>{!online ? 'No network connection' : registry?.connected ? 'OrahAI gateway connected' : registryLoading ? 'Checking OrahAI gateway' : 'OrahAI gateway unavailable'}</span>
          <span className="local-badge">{registry?.connected ? 'API LIVE' : 'API OFF'}</span>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <button className="icon-button mobile-menu" aria-label="Open conversation sidebar" onClick={() => setSidebarOpen(true)} data-testid="button-open-sidebar"><Menu size={19} /></button>
          <div className="topbar-context"><span className="context-label">LOCAL WORKSPACE</span><span className="context-separator">/</span><span className="context-current">{active?.title ?? 'A private space to think'}</span></div>
          <div className={`connection-pill ${!online || !registry?.connected ? 'connection-offline' : ''}`} data-testid="status-connection">
            {online && registry?.connected ? <Wifi size={13} /> : <WifiOff size={13} />}<span>{online && registry?.connected ? 'Gateway ready' : 'Unavailable'}</span>
          </div>
          {active && <label className="model-switch">
            <span className="model-indicator" />
            <select aria-label="Choose OrahAI model or routing mode" value={active.mode} onChange={(event) => changeMode(event.target.value)} data-testid="select-model" disabled={!modeOptions.length && !installedModels.length}>
              {modeOptions.length ? <optgroup label="OrahAI routing modes">{modeOptions.map((mode) => <option key={`mode-${mode}`} value={mode}>{mode === 'auto' ? 'Orah Nexus · Automatic' : mode === 'fast' ? 'Orah Pulse · Fast' : mode === 'reason' ? 'Orah Cortex · Reasoning' : mode === 'code' ? 'Orah Forge · Coding' : mode === 'multi' ? 'Orah Synapse · Multi' : `${mode} mode`}</option>)}</optgroup> : null}
              {installedModels.length ? <optgroup label="Available OrahAI models">{installedModels.map((modelId) => <option key={modelId} value={modelId}>{modelId === 'orahai-auto:latest' ? `Orah Nexus · Automatic (${modelId})` : modelId}</option>)}</optgroup> : null}
              {!modeOptions.length && !installedModels.length && <option value={active.mode}>{registryLoading ? 'Discovering models…' : 'Models unavailable'}</option>}
            </select><ChevronDown size={13} />
          </label>}
        </header>
        {registryError && <div className="registry-alert" role="status" data-testid="status-model-error"><CircleHelp size={14} /><span>{registryError}</span><button onClick={() => { setRegistryLoading(true); setRegistryError(''); fetchModelRegistry().then((data) => { setRegistry(data); setRegistryError(''); }).catch((e) => setRegistryError(e.message || 'Could not reach the OrahAI gateway.')).finally(() => setRegistryLoading(false)); }} data-testid="button-retry-model-discovery">Retry</button></div>}
        {storageError && <div className="registry-alert storage-alert" role="alert" data-testid="status-storage-error"><CircleHelp size={14} /><span>{storageError}</span></div>}
        <div className="conversation-stage">
          {!active || active.messages.length === 0 ? (
            <div className="welcome" data-testid="welcome-screen">
              <div className="welcome-mark"><span /></div>
              <div className="welcome-kicker"><span className="kicker-line" />PRIVATE BY DESIGN<span className="kicker-line" /></div>
              <h1>Your models.<br /><em>Your space.</em></h1>
              <p className="welcome-copy">A private workspace for the models already running in your Termux setup.<br className="desktop-break" /> No paid hosted AI model calls.</p>
              <div className="model-status-card">
                <div className="status-orbit"><span className="orbit-core" /></div>
                <div className="model-status-copy"><strong>{registryLoading ? 'Checking OrahAI gateway' : registry?.connected ? 'OrahAI gateway connected' : 'OrahAI gateway unavailable'}</strong><span>{registryLoading ? 'Requesting the authenticated model list' : registryError || `${installedCount} ${installedCount === 1 ? 'model' : 'models'} returned by the connected API`}</span></div>
                <span className={`model-status-state ${registry?.connected ? 'ready' : ''}`}>{registryLoading ? 'CHECKING' : registry?.connected ? 'READY' : 'OFFLINE'}</span>
              </div>
              {registry?.models.length ? <div className="installed-models" data-testid="list-installed-models"><span>{registry.transport === 'account' ? 'MODELS FROM THE ACCOUNT API' : 'MODELS FROM THE ORAHAI GATEWAY'}</span><div>{registry.models.map((modelId) => <code key={modelId} data-testid={`model-installed-${modelId}`}>{modelId}</code>)}</div></div> : null}
              <div className="prompt-caption">Start with a thought</div>
              <div className="prompt-grid">
                <button className="prompt-card" onClick={() => { setDraft('Help me think through a decision I have been putting off.'); textareaRef.current?.focus(); }} data-testid="button-prompt-decision"><span className="prompt-mark">01</span><span>Talk through a decision</span><ArrowUp size={15} /></button>
                <button className="prompt-card" onClick={() => { setDraft('Help me turn this rough idea into a clear plan.'); textareaRef.current?.focus(); }} data-testid="button-prompt-idea"><span className="prompt-mark">02</span><span>Shape a rough idea</span><ArrowUp size={15} /></button>
                <button className="prompt-card" onClick={() => { setDraft('Explain this simply, then give me a practical example.'); textareaRef.current?.focus(); }} data-testid="button-prompt-explain"><span className="prompt-mark">03</span><span>Make a hard thing clear</span><ArrowUp size={15} /></button>
              </div>
              <div className="welcome-note"><span className="note-rule" />Local inference. Conversations stay in this browser.</div>
            </div>
          ) : (
            <div className="messages-wrap">
              <div className="thread-meta"><span className="thread-date">{new Date(active.createdAt).toLocaleDateString(undefined, { month: 'long', day: 'numeric', year: 'numeric' })}</span><span className="thread-rule" /><span>{active.messages.length} turns in this chat</span></div>
              <div className="messages" data-testid="conversation-messages">
                {active.messages.map((message) => <article className={`message message-${message.role}`} key={message.id} data-testid={`message-${message.role}-${message.id}`}>
                  {message.role === 'assistant' && <div className="assistant-avatar" aria-hidden="true"><span /></div>}
                  <div className="message-body">
                    <div className="message-byline">{message.role === 'user' ? 'You' : 'OrahAI'}<span>{new Date(message.createdAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</span></div>
                    {message.images?.length ? <div className="message-images">{message.images.map((image, index) => <img key={`${message.id}-image-${index}`} src={image} alt={`Attached image ${index + 1}`} loading="lazy" data-testid={`image-message-${message.id}-${index}`} />)}</div> : null}
                    <div className={`message-content ${message.role === 'assistant' ? 'assistant-content' : ''}`} data-testid={`text-message-${message.id}`}>{(message.content ? renderLinks(message.content) : null) || (loading && message.role === 'assistant' ? <span className="thinking"><i /><i /><i /><span>{phase || 'Waiting for local model'}</span></span> : null)}</div>
                    {message.role === 'assistant' && !!message.content && <div className="answer-actions"><button className="copy-button" onClick={() => void copyAnswer(message)} aria-label="Copy answer" data-testid={`button-copy-${message.id}`}><Copy size={13} />{copiedId === message.id ? 'Copied' : 'Copy'}</button>{!loading && active.messages.at(-1)?.id === message.id && <button className="copy-button" onClick={retryLast} aria-label="Retry response" data-testid="button-retry-answer"><RotateCcw size={12} />Retry</button>}</div>}
                  </div>
                </article>)}
                {error && <div className="error-notice" role="alert" data-testid="status-chat-error"><div><strong>Response interrupted</strong><span>{error}</span></div><button onClick={retryLast} disabled={loading} data-testid="button-retry"><RotateCcw size={13} /> Retry</button></div>}
                <div ref={endRef} />
              </div>
            </div>
          )}
        </div>
        <div className="composer-area">
          {active && active.messages.length > 0 && <div className="composer-model-note"><span className={`model-note-dot ${registry?.connected ? '' : 'dot-offline'}`} />{registry?.connected ? `Routing: ${active.mode}` : 'Waiting for OrahAI gateway'}{phase ? <span className="phase-label">{phase}</span> : null}</div>}
          <form className="composer" onSubmit={(event) => { event.preventDefault(); void send(); }}>
            <textarea ref={textareaRef} value={draft} onChange={(event) => { setDraft(event.target.value); event.currentTarget.style.height = 'auto'; event.currentTarget.style.height = `${Math.min(event.currentTarget.scrollHeight, 180)}px`; }} onKeyDown={handleKeyDown} placeholder="Message your local model…" rows={1} aria-label="Message OrahAI" data-testid="input-chat-message" />
            <div className="composer-bottom"><span className="composer-hint"><kbd>↵</kbd> send <span>·</span> <kbd>⇧ ↵</kbd> new line</span>
              {loading ? <button type="button" className="send-button stop-button" onClick={() => abortRef.current?.abort()} aria-label="Stop response" data-testid="button-stop-response"><Square size={13} fill="currentColor" /></button> : <button type="submit" className="send-button" disabled={!draft.trim()} aria-label="Send message" data-testid="button-send-message"><ArrowUp size={17} /></button>}
            </div>
          </form>
          <div className="disclaimer">Requests go to your OrahAI gateway for local Termux inference. Chats are saved in this browser.</div>
        </div>
      </section>
    </main>
  );
}
function Router() { return <RoutedErrorBoundary><Switch><Route path="/" component={Home} /><Route component={NotFound} /></Switch></RoutedErrorBoundary>; }
function RoutedErrorBoundary({ children }: { children: ReactNode }) {
  const [location] = useLocation();
  return <ErrorBoundary resetKey={location}>{children}</ErrorBoundary>;
}
function App() { return <QueryClientProvider client={queryClient}><TooltipProvider><WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, '')}><Router /></WouterRouter><Toaster /></TooltipProvider></QueryClientProvider>; }
export default App;
