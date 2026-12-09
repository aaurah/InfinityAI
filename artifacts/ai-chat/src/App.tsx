import { type KeyboardEvent as ReactKeyboardEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ErrorBoundary } from '@/components/error-boundary';
import { Toaster } from '@/components/ui/toaster';
import { TooltipProvider } from '@/components/ui/tooltip';
import NotFound from '@/pages/not-found';
import { Route, Switch, useLocation, Router as WouterRouter } from 'wouter';
import { ArrowUp, Check, ChevronDown, Copy, Menu, MessageSquareText, Pencil, Plus, Search, Sparkles, Square, Trash2, X } from 'lucide-react';

type Model = 'gpt-6.1-sol' | 'gpt-6-luna';
type Message = { id: string; role: 'user' | 'assistant'; content: string; createdAt: number };
type Conversation = { id: string; title: string; createdAt: number; updatedAt: number; model: Model; messages: Message[] };

const STORAGE_KEY = 'kindred-conversations-v1';
const queryClient = new QueryClient();
const makeId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;

function readConversations(): Conversation[] {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (!stored) return [];
    const parsed = JSON.parse(stored);
    return Array.isArray(parsed) ? parsed.filter((item) => item && typeof item.id === 'string' && Array.isArray(item.messages)) : [];
  } catch {
    return [];
  }
}

function Home() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [draft, setDraft] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [storageReady, setStorageReady] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const initial = readConversations();
    setConversations(initial);
    setStorageReady(true);
  }, []);

  useEffect(() => {
    if (storageReady) {
      try { localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations)); } catch { /* Keep the workspace usable if storage is unavailable. */ }
    }
  }, [conversations, storageReady]);

  const active = conversations.find((item) => item.id === activeId) ?? null;
  const sorted = useMemo(() => [...conversations].sort((a, b) => b.updatedAt - a.updatedAt), [conversations]);
  const filtered = sorted.filter((item) => item.title.toLowerCase().includes(query.toLowerCase()));

  useEffect(() => {
    if (active?.messages.length) endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [active?.messages.length, active?.messages.at(-1)?.content]);

  const createConversation = (model: Model = 'gpt-6.1-sol') => {
    const now = Date.now();
    const item: Conversation = { id: makeId(), title: 'New conversation', createdAt: now, updatedAt: now, model, messages: [] };
    setConversations((previous) => [item, ...previous]);
    setActiveId(item.id);
    setError('');
    setDraft('');
    setSidebarOpen(false);
    window.setTimeout(() => textareaRef.current?.focus(), 50);
    return item.id;
  };

  useEffect(() => {
    const onShortcut = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        createConversation();
      }
    };
    window.addEventListener('keydown', onShortcut);
    return () => window.removeEventListener('keydown', onShortcut);
  }, []);

  const updateConversation = (id: string, updater: (conversation: Conversation) => Conversation) => {
    setConversations((previous) => previous.map((conversation) => conversation.id === id ? updater(conversation) : conversation));
  };

  const streamReply = async (conversationId: string, history: Message[], userText: string, retry = false) => {
    const conversation = conversations.find((item) => item.id === conversationId);
    const model = conversation?.model ?? 'gpt-6.1-sol';
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError('');
    const assistantId = makeId();
    const now = Date.now();
    updateConversation(conversationId, (item) => ({
      ...item,
      updatedAt: now,
      messages: retry
        ? [...item.messages.slice(0, item.messages.findIndex((message) => message.id === history.at(-1)?.id) + 1), { id: assistantId, role: 'assistant', content: '', createdAt: now }]
        : [...item.messages, { id: assistantId, role: 'assistant', content: '', createdAt: now }],
    }));
    const requestMessages = retry
      ? history.filter((message) => message.role === 'user' || message.role === 'assistant').map(({ role, content }) => ({ role, content }))
      : [...history.map(({ role, content }) => ({ role, content })), { role: 'user' as const, content: userText }];
    try {
      const response = await fetch('/api/openai/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify({ model, messages: requestMessages }),
        signal: controller.signal,
      });
      if (!response.ok) {
        let detail = `The request could not be completed (${response.status}).`;
        try {
          const payload = await response.json();
          if (typeof payload.error === 'string') detail = payload.error;
        } catch { /* response may not be JSON */ }
        throw new Error(detail);
      }
      if (!response.body) throw new Error('The response stream was unavailable. Please try again.');
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let complete = false;
      while (!complete) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const frames = buffer.split(/\r?\n\r?\n/);
        buffer = frames.pop() ?? '';
        for (const frame of frames) {
          const data = frame.split(/\r?\n/).filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trim()).join('\n');
          if (!data) continue;
          let event: { content?: string; done?: boolean; error?: string };
          try { event = JSON.parse(data); } catch { continue; }
          if (event.error) throw new Error(event.error);
          if (event.content) {
            updateConversation(conversationId, (item) => ({
              ...item,
              updatedAt: Date.now(),
              messages: item.messages.map((message) => message.id === assistantId ? { ...message, content: message.content + event.content } : message),
            }));
          }
          if (event.done) complete = true;
        }
        if (done) complete = true;
      }
    } catch (caught) {
      if ((caught as Error).name !== 'AbortError') setError((caught as Error).message || 'Something went wrong while getting a response.');
    } finally {
      abortRef.current = null;
      setLoading(false);
    }
  };

  const send = async (override?: string) => {
    const text = (override ?? draft).trim();
    if (!text || loading) return;
    let id = activeId;
    let current = active;
    if (!id || !current) {
      id = createConversation();
      current = { id, title: text.length > 46 ? `${text.slice(0, 43).trimEnd()}…` : text, createdAt: Date.now(), updatedAt: Date.now(), model: 'gpt-6.1-sol', messages: [] };
      setConversations((previous) => previous.map((item) => item.id === id ? { ...item, title: current!.title } : item));
    }
    const conversationId = id;
    const existingMessages = current.messages;
    const title = current.messages.length === 0
      ? (text.length > 46 ? `${text.slice(0, 43).trimEnd()}…` : text)
      : current.title;
    updateConversation(conversationId, (item) => ({
      ...item,
      title,
      updatedAt: Date.now(),
      messages: [...item.messages, { id: makeId(), role: 'user', content: text, createdAt: Date.now() }],
    }));
    setDraft('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
    await streamReply(conversationId, existingMessages, text);
  };

  const retryLast = () => {
    if (!active || loading) return;
    const lastUser = [...active.messages].reverse().find((message) => message.role === 'user');
    if (!lastUser) return;
    const history = active.messages.slice(0, active.messages.findIndex((message) => message.id === lastUser.id) + 1);
    void streamReply(active.id, history, lastUser.content, true);
  };

  const deleteConversation = (conversation: Conversation) => {
    if (!window.confirm(`Delete “${conversation.title}”? This cannot be undone.`)) return;
    setConversations((previous) => previous.filter((item) => item.id !== conversation.id));
    if (activeId === conversation.id) setActiveId(null);
    if (editingId === conversation.id) setEditingId(null);
  };

  const saveRename = (id: string) => {
    const value = editTitle.trim();
    if (value) updateConversation(id, (item) => ({ ...item, title: value, updatedAt: Date.now() }));
    setEditingId(null);
  };

  const changeModel = (model: Model) => {
    if (!activeId) return;
    updateConversation(activeId, (item) => ({ ...item, model, updatedAt: Date.now() }));
  };

  const copyAnswer = async (message: Message) => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopiedId(message.id);
      window.setTimeout(() => setCopiedId(null), 1600);
    } catch {
      setError('Could not copy to clipboard. Check your browser permissions.');
    }
  };

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  };

  return (
    <main className="workspace" data-testid="chat-workspace">
      {sidebarOpen && <button className="mobile-scrim" aria-label="Close conversation sidebar" onClick={() => setSidebarOpen(false)} data-testid="button-close-sidebar" />}
      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`} aria-label="Conversation history">
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true"><Sparkles size={17} strokeWidth={2.1} /></div>
          <span className="brand-name">kindred<span className="brand-dot">.</span></span>
          <button className="icon-button sidebar-close" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} data-testid="button-sidebar-close"><X size={18} /></button>
        </div>
        <button className="new-chat-button" onClick={() => createConversation()} data-testid="button-new-chat">
          <Plus size={17} strokeWidth={2.2} /><span>New conversation</span><kbd>⌘ K</kbd>
        </button>
        <label className="search-field">
          <Search size={15} aria-hidden="true" />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Find a conversation" aria-label="Search conversations" data-testid="input-search-conversations" />
          {query && <button type="button" className="search-clear" aria-label="Clear search" onClick={() => setQuery('')} data-testid="button-clear-search"><X size={13} /></button>}
        </label>
        <div className="history-heading"><span>Your history</span><span className="history-count">{conversations.length}</span></div>
        <div className="conversation-list" data-testid="list-conversations">
          {!storageReady ? (
            <div className="history-skeleton" data-testid="status-history-loading"><i /><i /><i /></div>
          ) : filtered.length ? filtered.map((conversation) => (
            <div className={`conversation-row ${conversation.id === activeId ? 'conversation-active' : ''}`} key={conversation.id} data-testid={`conversation-row-${conversation.id}`}>
              {editingId === conversation.id ? (
                <form className="rename-form" onSubmit={(event) => { event.preventDefault(); saveRename(conversation.id); }}>
                  <input autoFocus value={editTitle} onChange={(event) => setEditTitle(event.target.value)} aria-label="Conversation title" data-testid={`input-rename-${conversation.id}`} onKeyDown={(event) => { if (event.key === 'Escape') setEditingId(null); }} />
                  <button type="submit" aria-label="Save title" data-testid={`button-save-rename-${conversation.id}`}><Check size={14} /></button>
                  <button type="button" aria-label="Cancel rename" onClick={() => setEditingId(null)} data-testid={`button-cancel-rename-${conversation.id}`}><X size={14} /></button>
                </form>
              ) : (
                <>
                  <button className="conversation-select" onClick={() => { setActiveId(conversation.id); setError(''); setSidebarOpen(false); }} data-testid={`button-select-conversation-${conversation.id}`}>
                    <MessageSquareText size={15} className="row-chat-icon" />
                    <span className="conversation-title">{conversation.title}</span>
                  </button>
                  <div className="row-actions">
                    <button className="row-action" aria-label={`Rename ${conversation.title}`} title="Rename" onClick={() => { setEditingId(conversation.id); setEditTitle(conversation.title); }} data-testid={`button-rename-${conversation.id}`}><Pencil size={13} /></button>
                    <button className="row-action danger-action" aria-label={`Delete ${conversation.title}`} title="Delete" onClick={() => deleteConversation(conversation)} data-testid={`button-delete-${conversation.id}`}><Trash2 size={13} /></button>
                  </div>
                </>
              )}
            </div>
          )) : (
            <div className="history-empty" data-testid="status-history-empty">
              {query ? <><span>No matches</span><small>Try a different search.</small></> : <><span>A clean slate.</span><small>Your conversations will live here.</small></>}
            </div>
          )}
        </div>
        <div className="sidebar-foot">
          <span className="status-indicator" />
          <span>Private on this device</span>
          <span className="local-badge">LOCAL</span>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <button className="icon-button mobile-menu" aria-label="Open conversation sidebar" onClick={() => setSidebarOpen(true)} data-testid="button-open-sidebar"><Menu size={20} /></button>
          <div className="topbar-context">
            <span className="context-label">PERSONAL WORKSPACE</span>
            <span className="context-separator">/</span>
            <span className="context-current">{active?.title ?? 'A place to think out loud'}</span>
          </div>
          {active && <label className="model-switch">
            <span className={`model-indicator ${active.model === 'gpt-6-luna' ? 'luna' : ''}`} />
            <select aria-label="Choose AI model" value={active.model} onChange={(event) => changeModel(event.target.value as Model)} data-testid="select-model">
              <option value="gpt-6.1-sol">Sol · thoughtful</option>
              <option value="gpt-6-luna">Luna · quick</option>
            </select>
            <ChevronDown size={13} />
          </label>}
        </header>

        <div className="conversation-stage">
          {!active || active.messages.length === 0 ? (
            <div className="welcome" data-testid="welcome-screen">
              <div className="welcome-kicker"><span className="kicker-line" />YOUR THOUGHT PARTNER<span className="kicker-line" /></div>
              <h1>Good questions<br />make <em>good things.</em></h1>
              <p className="welcome-copy">A little space to wonder, work something through,<br className="desktop-break" /> or see where an idea takes you.</p>
              <div className="prompt-caption">A few places to begin</div>
              <div className="prompt-grid">
                <button className="prompt-card prompt-sage" onClick={() => { setDraft('Help me untangle a decision I have been putting off.'); textareaRef.current?.focus(); }} data-testid="button-prompt-decision">
                  <span className="prompt-mark">01</span><span>Help me think through<br />a tricky decision</span><ArrowUp size={15} />
                </button>
                <button className="prompt-card prompt-sand" onClick={() => { setDraft('I have a rough idea. Help me shape it into something real.'); textareaRef.current?.focus(); }} data-testid="button-prompt-idea">
                  <span className="prompt-mark">02</span><span>Turn a half-formed idea<br />into a real plan</span><ArrowUp size={15} />
                </button>
                <button className="prompt-card prompt-blue" onClick={() => { setDraft('Explain a complicated topic to me simply, with an example.'); textareaRef.current?.focus(); }} data-testid="button-prompt-explain">
                  <span className="prompt-mark">03</span><span>Make something complex<br />feel simple</span><ArrowUp size={15} />
                </button>
              </div>
              <div className="welcome-note"><Sparkles size={13} className="note-star" aria-hidden="true" /> No account. No fuss. Just start.</div>
            </div>
          ) : (
            <div className="messages-wrap">
              <div className="thread-meta"><span className="thread-date">{new Date(active.createdAt).toLocaleDateString(undefined, { month: 'long', day: 'numeric', year: 'numeric' })}</span><span className="thread-rule" /><span>{active.messages.length} {active.messages.length === 1 ? 'message' : 'messages'}</span></div>
              <div className="messages" data-testid="conversation-messages">
                {active.messages.map((message) => (
                  <article className={`message message-${message.role}`} key={message.id} data-testid={`message-${message.role}-${message.id}`}>
                    {message.role === 'assistant' && <div className="assistant-avatar" aria-hidden="true"><Sparkles size={14} /></div>}
                    <div className="message-body">
                      <div className="message-byline">{message.role === 'user' ? 'You' : 'Kindred'}<span>{new Date(message.createdAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</span></div>
                      <div className={`message-content ${message.role === 'assistant' ? 'assistant-content' : ''}`} data-testid={`text-message-${message.id}`}>
                        {message.content || (loading && message.role === 'assistant' ? <span className="thinking"><i /><i /><i /><span>Thinking it through</span></span> : null)}
                      </div>
                      {message.role === 'assistant' && !!message.content && <button className="copy-button" onClick={() => void copyAnswer(message)} aria-label="Copy answer" data-testid={`button-copy-${message.id}`}><Copy size={13} />{copiedId === message.id ? 'Copied' : 'Copy'}</button>}
                    </div>
                  </article>
                ))}
                {error && <div className="error-notice" role="alert" data-testid="status-chat-error"><div><strong>That didn’t come through.</strong><span>{error}</span></div><button onClick={retryLast} disabled={loading} data-testid="button-retry">Try again</button></div>}
                <div ref={endRef} />
              </div>
            </div>
          )}
        </div>

        <div className="composer-area">
          {active && active.messages.length > 0 && <div className="composer-model-note"><span className="model-note-dot" />{active.model === 'gpt-6-luna' ? 'Luna' : 'Sol'} is here with you</div>}
          <form className="composer" onSubmit={(event) => { event.preventDefault(); void send(); }}>
            <textarea ref={textareaRef} value={draft} onChange={(event) => { setDraft(event.target.value); event.currentTarget.style.height = 'auto'; event.currentTarget.style.height = `${Math.min(event.currentTarget.scrollHeight, 180)}px`; }} onKeyDown={handleKeyDown} placeholder="Ask anything, or just start somewhere…" rows={1} aria-label="Message Kindred" data-testid="input-chat-message" />
            <div className="composer-bottom">
              <span className="composer-hint"><kbd>↵</kbd> to send <span>·</span> <kbd>⇧ ↵</kbd> new line</span>
              {loading ? (
                <button type="button" className="send-button stop-button" onClick={() => abortRef.current?.abort()} aria-label="Stop response" data-testid="button-stop-response"><Square size={14} fill="currentColor" /></button>
              ) : (
                <button type="submit" className="send-button" disabled={!draft.trim()} aria-label="Send message" data-testid="button-send-message"><ArrowUp size={18} /></button>
              )}
            </div>
          </form>
          <div className="disclaimer">Kindred can make mistakes. Trust your judgment, too.</div>
        </div>
      </section>
    </main>
  );
}

function Router() {
  return <RoutedErrorBoundary><Switch><Route path="/" component={Home} /><Route component={NotFound} /></Switch></RoutedErrorBoundary>;
}

function RoutedErrorBoundary({ children }: { children: ReactNode }) {
  const [location] = useLocation();
  return <ErrorBoundary resetKey={location}>{children}</ErrorBoundary>;
}

function App() {
  return <QueryClientProvider client={queryClient}><TooltipProvider><WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, '')}><Router /></WouterRouter><Toaster /></TooltipProvider></QueryClientProvider>;
}

export default App;
