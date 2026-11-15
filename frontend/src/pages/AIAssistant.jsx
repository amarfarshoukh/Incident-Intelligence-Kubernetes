import { useState, useRef, useEffect } from "react";
import {
  Sparkles,
  BarChart3,
  MapPin,
  FileText,
  Clock3,
  Download,
  Send,
  ShieldCheck,
  AlertTriangle,
  ChevronDown,
  Loader2,
  Plus,
  Trash2,
  Pencil,
  Check,
  X,
  MessageSquare,
  BookOpen,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Globe2,
  Languages,
} from "lucide-react";

const API_BASE = "/api";

const STORAGE_KEY = "cnrsl_ai_assistant_chats_v2";
const ACTIVE_CHAT_KEY = "cnrsl_ai_assistant_active_chat_v2";

const LANGUAGE_OPTIONS = [
  { value: "auto", label: "Auto", short: "Auto" },
  { value: "en", label: "English", short: "EN" },
  { value: "ar", label: "Arabic", short: "AR" },
  { value: "fr", label: "French", short: "FR" },
];

const ATTENTION_NOTE =
  "Tip: use the language selector to keep all answers in Arabic, English, or French. If left on Auto, the assistant follows the question language or any language explicitly mentioned.";

const PREPARED_QUESTIONS = {
  English: [
    "Hello",
    "What is AI?",
    "What are the most reported incident categories this month?",
    "Show incidents by location for the last 7 days.",
    "What are the highest-risk locations in Lebanon during 2020?",
    "What are the highest-risk locations in Arabic?",
    "What are the highest-risk locations in French?",
    "Generate a report for industrial explosion in 2020.",
    "Generate a report for explosion in 2020 in Arabic.",
    "Generate a report for explosion in 2020 in French.",
    "Give me 5 epidemic between 1/1/2019 and 2/2/2021.",
    "Give me 5 incidents after 2025 where source is nna in Arabic year 2023.",
    "Show me 3 epidemic with low threat level.",
    "What is the average response time for incidents?",
    "List recent incidents that are still open.",
    "What is the source of number 2?",
    "What are the threat distributions in 2020?",
    "Give me 10 high threat airstrikes in 2024 with medical tags and actor tags.",
    "Give me 5 incidents before 2/2/2026.",
    "Give me 5 incidents after 2/2/2026.",
    "Show me 5 incidents between 2/1/2019 and 1/2/2021.",
    "Show me 5 incidents where source type is Telegram.",
    "Show me 5 incidents where source is MTVLebanonNews.",
    "Show me 5 incidents without location.",
    "Show me 5 incidents with location.",
    "How many epidemic happened in 2020?",
    "Give me 5 low threat epidemic incidents in Arabic.",
    "Give me 5 French news incidents from 2020.",
    "What happened in Tyre during 2020?",
    "Show hotspots in 2020 in Arabic.",
    "Show emerging locations in 2021.",
    "Generate an executive report for high threat incidents in 2020.",
    "Give me the source of this news: ",
    "Explosion reported in Beirut.",
  ],

  Arabic: [
    "مرحبا",
    "حوادث في بيروت سنة 2026",
    "حركات في جبيل",
    "اعطني 5 حوادث سنة 2020",
    "اعطني اكثر المواقع خطورة سنة 2020",
    "غارة إسرائيلية على بنت جبيل",
    "ما مصدر الخبر رقم 2؟",
    "اعطني 5 غارات سنة 2024",
    "اعطني 5 حوادث قبل 2025",
    "اعطني 5 حوادث سير قبل 2025",
    "اعطني 5 حوادث بعد 2025",
    "اعطني 5 حوادث بين 1/1/2019 و 2/2/2021",
    "اعطني 5 حوادث المصدر هو nna باللغة العربية سنة 2023",
    "اعطني 5 حوادث بدون موقع",
    "اعطني 5 حوادث مع موقع",
    "اعطني 5 حوادث مع ضحايا",
    "اعطني 5 حوادث بدون ضحايا",
    "اعطني 5 حوادث مع إسعاف",
    "اذكر الغارات في 2024 مع موقع",
    "اذكر الغارات في 2025؟",
    "اذكر حوادث مع ضحايا في بيروت سنة 2021؟",
    "اعمل تقرير عن الانفجارات سنة 2020 باللغة العربية",
    "ماذا حدث في صور سنة 2026؟",
    "ما مصدر هذا الخبر؟",
  ],

  French: [
    "Bonjour",
    "Donne moi des incidents de 2018",
    "Donne moi des airstrikes dans l'année 2024",
    "Donne moi 5 incidents avant 2021",
    "Liste 2 incidents après 2025 dont la source est nna",
    "List une explosion est arrivée l'année 2021",
    "Quelle est la source du numéro 2 ?",
    "Quelles sont les catégories d’incidents les plus signalées en 2020 ?",
    "Donne moi 5 frappes aériennes en 2026.",
    "Donne moi 5 incidents après 2025.",
    "Donne moi 5 incidents entre 1/1/2019 et 2/2/2021.",
    "Donne moi 5 incidents dont la source est nna en arabe en 2023.",
    "Donne moi 5 incidents sans localisation.",
    "Donne moi 5 incidents avec localisation.",
    "Donne moi 5 incidents avec victimes.",
    "Donne moi 5 incidents sans victimes.",
    "Donne moi 5 incidents avec tags médicaux.",
    "Donne moi 5 incidents avec les ngo comme acteur.",
    "Combien de frappes aériennes ont eu lieu en 2025 ?",
    "Combien de victimes ont été signalées à Beyrouth en 2021 ?",
    "Quels sont les lieux les plus risqués au Liban en 2020 ?",
    "Génère un rapport sur les explosions en 2020 en français.",
    "Quelle est la source de cette information numero 5?",
  ],
};

const SUGGESTED_QUESTIONS = [
  { icon: BarChart3, title: "What are the most reported incident categories this month?", desc: "Tested English analytics question.", color: "bg-blue-500/15 text-blue-400" },
  { icon: MapPin, title: "Show incidents by location for the last 7 days.", desc: "Tested location aggregation question.", color: "bg-emerald-500/15 text-emerald-400" },
  { icon: AlertTriangle, title: "اعطني 3 حوادث سير سنة 2025 مع موقع",desc:"Tested vehicle accident question.", color: "bg-red-500/15 text-red-400" },
  { icon: FileText, title: "Generate a report for industrial explosion in 2020.", desc: "Tested report question.", color: "bg-orange-500/15 text-orange-400" },
  { icon: Clock3, title: "5.	Donne moi 5 epidemic entre 1/1/2019 et 2/2/2021.", desc: "Tested date-range incident question.", color: "bg-cyan-500/15 text-cyan-400" },
  { icon: Download, title: "What are the highest-risk locations in Lebanon during 2020?", desc: "Tested risk intelligence question.", color: "bg-pink-500/15 text-pink-400" },
];

function createChat(title = "New chat") {
  const now = new Date();
  return {
    id: `chat_${now.getTime()}_${Math.random().toString(16).slice(2)}`,
    title,
    messages: [],
    outputLanguage: "auto",
    createdAt: now.toISOString(),
    updatedAt: now.toISOString(),
  };
}

function formatTime() {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function shortTitle(text) {
  const cleaned = String(text || "").replace(/\s+/g, " ").trim();
  if (!cleaned) return "New chat";
  return cleaned.length > 42 ? cleaned.slice(0, 42) + "..." : cleaned;
}

function ThreatBadge({ level }) {
  const normalized = String(level || "").toUpperCase();
  const map = {
    CRITICAL: "bg-red-500/20 text-red-400 border-red-500/30",
    HIGH: "bg-orange-500/20 text-orange-400 border-orange-500/30",
    MEDIUM: "bg-yellow-500/20 text-yellow-400 border-yellow-500/30",
    LOW: "bg-green-500/20 text-green-400 border-green-500/30",
    VERY_LOW: "bg-slate-500/20 text-slate-400 border-slate-500/30",
  };
  if (!level) return null;
  return <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${map[normalized] || "bg-slate-500/20 text-slate-400 border-slate-500/30"}`}>{normalized.replace("_", " ")}</span>;
}

function CategoryTable({ data }) {
  if (!Array.isArray(data) || !data.length) return null;
  const max = Math.max(...data.map((r) => Number(r.count || r.incident_count || r.risk_score || 0))) || 1;
  return (
    <div className="mt-3 space-y-2">
      {data.slice(0, 10).map((r, i) => {
        const label = r.label || r.category_label || r.category || r.location || r.location_name || r.threat_level || "Unknown";
        const value = Number(r.count || r.incident_count || r.risk_score || 0);
        return (
          <div key={i}>
            <div className="flex justify-between text-xs mb-1 gap-3">
              <span className="text-slate-300 truncate max-w-[75%]">{label}</span>
              <span className="text-violet-400 font-semibold">{value}</span>
            </div>
            <div className="w-full bg-[#1e2535] rounded-full h-1.5">
              <div className="bg-violet-500 h-1.5 rounded-full" style={{ width: `${Math.max(4, (value / max) * 100)}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function IncidentCards({ data }) {
  if (!Array.isArray(data) || !data.length) return null;
  return (
    <div className="mt-3 space-y-2">
      {data.slice(0, 5).map((r, i) => (
        <div key={i} className="bg-[#0d1117] border border-[#2b3444] rounded-lg p-2.5 text-xs">
          <div className="flex items-start gap-2 justify-between">
            <div className="flex-1 min-w-0">
              <p className="text-white font-semibold">{r.incident_subcategory_label || r.incident_category_label || r.incident_subcategory || r.incident_category || "Unknown incident"}</p>
              <p className="text-slate-400 mt-0.5">{r.location_name || r.location || "Unspecified"}{r.article_date ? ` • ${String(r.article_date).slice(0, 19)}` : ""}</p>
              {r.text_preview && <p className="text-slate-500 mt-1 leading-relaxed whitespace-pre-wrap">{r.text_preview}</p>}
              {(r.source || r.source_type) && <p className="text-slate-500 mt-1">Source: {r.source_type || "Unknown"} — {r.source || "Unknown"}</p>}
            </div>
            <div className="shrink-0"><ThreatBadge level={r.threat_level} /></div>
          </div>
        </div>
      ))}
    </div>
  );
}

function isAggregateRow(row) {
  if (!row || typeof row !== "object") return false;
  return Boolean(
    "count" in row ||
    "incident_count" in row ||
    "risk_score" in row ||
    "high_critical" in row ||
    "high_threat_count" in row ||
    "label" in row ||
    "category" in row ||
    "location" in row ||
    "threat_level" in row
  ) && !isIncidentRow(row);
}

function isIncidentRow(row) {
  if (!row || typeof row !== "object") return false;
  return Boolean(
    row.id ||
    row.text_preview ||
    row.article_date ||
    row.source ||
    row.source_type ||
    row.incident_subcategory ||
    row.incident_category ||
    row.incident_subcategory_label ||
    row.incident_category_label
  );
}

function StructuredData({ message }) {
  const intelligence = message?.intelligence || {};
  const ui = message?.ui || {};
  const task = intelligence?.task || ui?.kind || "";

  const aggregateTasks = new Set([
    "top_categories",
    "top_locations",
    "high_risk_locations",
    "threat_distribution",
    "threat_evolution",
    "hotspots",
    "emerging_locations",
    "advanced_count",
    "count_by_category",
    "casualty_summary",
  ]);

  if (aggregateTasks.has(task)) {
    const tableData =
      (Array.isArray(ui?.table) && ui.table.length && ui.table) ||
      (Array.isArray(intelligence?.data) && intelligence.data) ||
      [];

    if (Array.isArray(tableData) && tableData.length && isAggregateRow(tableData[0])) {
      return <CategoryTable data={tableData} />;
    }
    return null;
  }

  const cardData =
    (Array.isArray(ui?.cards) && ui.cards.length && ui.cards) ||
    (Array.isArray(intelligence?.data) && intelligence.data) ||
    (Array.isArray(message?.topMatches) && message.topMatches) ||
    [];

  if (!Array.isArray(cardData) || !cardData.length) return null;

  if (isAggregateRow(cardData[0])) {
    return <CategoryTable data={cardData} />;
  }

  const incidents = cardData.filter(isIncidentRow);
  if (!incidents.length) return null;

  return <IncidentCards data={incidents} />;
}

function MessageBubble({ msg }) {
  const isUser = msg.role === "user";
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} mb-4`}>
      {!isUser && <div className="w-7 h-7 rounded-lg bg-violet-600/20 flex items-center justify-center text-violet-400 shrink-0 mr-2 mt-0.5"><Sparkles size={14} /></div>}
      <div className={`${isUser ? "max-w-[68%]" : "max-w-[82%]"}`}>
        {isUser ? (
          <div className="bg-violet-600 rounded-2xl rounded-tr-sm px-4 py-2.5 text-white text-sm leading-relaxed whitespace-pre-wrap">{msg.content}</div>
        ) : (
          <div className="bg-[#111827] border border-[#2b3444] rounded-2xl rounded-tl-sm px-4 py-3">
            {msg.error ? (
              <div className="flex items-center gap-2 text-red-400 text-sm"><AlertTriangle size={14} /><span>{msg.content}</span></div>
            ) : (
              <><p className="text-slate-200 text-sm leading-relaxed whitespace-pre-wrap">{msg.content}</p><StructuredData message={msg} /></>
            )}
          </div>
        )}
        <p className={`text-[10px] text-slate-600 mt-1 ${isUser ? "text-right" : "text-left"}`}>{msg.time}</p>
      </div>
    </div>
  );
}

function TypingIndicator() {
  return (
    <div className="flex items-start mb-4">
      <div className="w-7 h-7 rounded-lg bg-violet-600/20 flex items-center justify-center text-violet-400 shrink-0 mr-2 mt-0.5"><Sparkles size={14} /></div>
      <div className="bg-[#111827] border border-[#2b3444] rounded-2xl rounded-tl-sm px-4 py-3">
        <div className="flex items-center gap-1.5">
          {[0, 1, 2].map((i) => <span key={i} className="w-1.5 h-1.5 bg-violet-400 rounded-full animate-bounce" style={{ animationDelay: `${i * 0.15}s` }} />)}
        </div>
      </div>
    </div>
  );
}

function LanguageSelector({ value, onChange, compact = false }) {
  const [open, setOpen] = useState(false);
  const selected = LANGUAGE_OPTIONS.find((l) => l.value === value) || LANGUAGE_OPTIONS[0];
  return (
    <div className="relative">
      <button onClick={() => setOpen((v) => !v)} className={`flex items-center gap-2 rounded-lg border border-[#2b3444] bg-[#111827] hover:border-violet-500/50 hover:bg-[#1a1f29] transition ${compact ? "px-2.5 py-2 text-xs" : "px-3 py-2 text-xs font-semibold"} text-slate-200`} title="Choose the default answer language for this chat">
        <Languages size={15} className="text-violet-400" />
        <span>{compact ? selected.short : `Answer: ${selected.label}`}</span>
        <ChevronDown size={13} className="text-slate-500" />
      </button>
      {open && (
        <div className="absolute bottom-full mb-2 right-0 w-40 bg-[#0f141d] border border-[#2b3444] rounded-xl shadow-2xl overflow-hidden z-[120]">
          {LANGUAGE_OPTIONS.map((lang) => (
            <button key={lang.value} onClick={() => { onChange(lang.value); setOpen(false); }} className={`w-full text-left px-3 py-2 text-xs hover:bg-[#1a1f29] transition ${value === lang.value ? "text-violet-300 bg-violet-600/10" : "text-slate-300"}`}>{lang.label}</button>
          ))}
        </div>
      )}
    </div>
  );
}

function PreparedQuestionsModal({ open, onClose, onPick }) {
  const [activeLang, setActiveLang] = useState("English");
  const [search, setSearch] = useState("");
  if (!open) return null;
  const questions = PREPARED_QUESTIONS[activeLang].filter((q) => q.toLowerCase().includes(search.toLowerCase()));
  return (
    <div className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-sm flex items-center justify-center p-6">
      <div className="w-full max-w-6xl max-h-[86vh] bg-[#0f141d] border border-[#2b3444] rounded-2xl shadow-2xl overflow-hidden flex flex-col">
        <div className="p-4 border-b border-[#2b3444] flex items-center justify-between">
          <div><h2 className="text-white font-bold text-lg flex items-center gap-2"><BookOpen size={18} className="text-violet-400" />Prepared Intelligence Questions</h2><p className="text-slate-400 text-xs mt-1">Choose a tested question or write a similar one manually.</p></div>
          <button onClick={onClose} className="w-9 h-9 rounded-lg hover:bg-white/5 flex items-center justify-center text-slate-400 hover:text-white transition"><X size={18} /></button>
        </div>
        <div className="px-4 pt-4"><div className="bg-rose-950/40 border border-rose-800/60 text-rose-100 rounded-xl p-3 text-xs leading-relaxed">{ATTENTION_NOTE}</div></div>
        <div className="p-4 flex flex-col md:flex-row gap-3">
          <div className="flex gap-2 shrink-0">
            {Object.keys(PREPARED_QUESTIONS).map((lang) => <button key={lang} onClick={() => setActiveLang(lang)} className={`px-4 py-2 rounded-lg text-sm font-semibold border transition ${activeLang === lang ? "bg-violet-600 text-white border-violet-500" : "bg-[#111827] text-slate-300 border-[#2b3444] hover:border-violet-500/50"}`}>{lang}</button>)}
          </div>
          <div className="relative flex-1"><Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search prepared questions..." className="w-full bg-[#111827] border border-[#2b3444] rounded-lg pl-9 pr-3 py-2 text-sm outline-none text-white placeholder:text-slate-500 focus:border-violet-500" /></div>
        </div>
        <div className="px-4 pb-4 overflow-auto">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {questions.map((q, i) => <button key={`${activeLang}-${i}`} onClick={() => { onPick(q); onClose(); }} className="text-left bg-[#111827]/80 border border-[#2b3444] rounded-xl p-3 hover:bg-[#1a1f29] hover:border-violet-500/50 transition group"><div className="flex gap-3"><div className="w-8 h-8 rounded-lg bg-violet-600/15 text-violet-400 flex items-center justify-center shrink-0"><Globe2 size={15} /></div><p className="text-sm text-slate-200 leading-relaxed group-hover:text-white">{q}</p></div></button>)}
          </div>
          {!questions.length && <div className="text-center text-slate-500 text-sm py-10">No prepared question matched your search.</div>}
        </div>
      </div>
    </div>
  );
}

function ChatHistoryPanel({ chats, activeChatId, onSelectChat, onNewChat, onDeleteChat, onRenameChat, collapsed, onToggle, onOpenPrepared }) {
  const [editingId, setEditingId] = useState(null);
  const [editValue, setEditValue] = useState("");
  const startRename = (chat) => { setEditingId(chat.id); setEditValue(chat.title); };
  const saveRename = () => { if (!editingId) return; onRenameChat(editingId, editValue.trim() || "Untitled chat"); setEditingId(null); setEditValue(""); };

  if (collapsed) {
    return (
      <div className="w-[54px] bg-[#080b10] border-r border-[#1f2937] flex flex-col items-center py-3 gap-2">
        <button onClick={onToggle} className="w-9 h-9 rounded-lg hover:bg-white/5 text-slate-400 hover:text-white flex items-center justify-center transition" title="Open sidebar"><PanelLeftOpen size={18} /></button>
        <button onClick={onNewChat} className="w-9 h-9 rounded-lg bg-violet-600 hover:bg-violet-500 text-white flex items-center justify-center transition" title="New chat"><Plus size={18} /></button>
        <button onClick={onOpenPrepared} className="w-9 h-9 rounded-lg bg-[#111827] border border-[#2b3444] hover:border-violet-500/50 text-slate-300 hover:text-white flex items-center justify-center transition" title="Prepared questions"><BookOpen size={17} /></button>
      </div>
    );
  }

  return (
    <div className="w-[280px] bg-[#080b10] border-r border-[#1f2937] flex flex-col h-full">
      <div className="p-3 border-b border-[#1f2937]">
        <div className="flex items-center justify-between mb-3"><h2 className="text-sm font-bold text-white flex items-center gap-2"><MessageSquare size={16} className="text-violet-400" />Chat History</h2><button onClick={onToggle} className="w-8 h-8 rounded-lg hover:bg-white/5 text-slate-400 hover:text-white flex items-center justify-center transition" title="Collapse sidebar"><PanelLeftClose size={17} /></button></div>
        <button onClick={onNewChat} className="w-full flex items-center justify-center gap-2 bg-violet-600 hover:bg-violet-500 rounded-lg py-2 text-sm font-semibold text-white transition"><Plus size={16} />New Chat</button>
        <button onClick={onOpenPrepared} className="w-full mt-2 flex items-center justify-center gap-2 bg-[#111827] hover:bg-[#1a1f29] border border-[#2b3444] hover:border-violet-500/50 rounded-lg py-2 text-sm font-semibold text-slate-200 transition"><BookOpen size={16} />Prepared Questions</button>
      </div>
      <div className="p-3"><div className="bg-rose-950/40 border border-rose-800/60 text-rose-100 rounded-lg p-2 text-[11px] leading-relaxed">{ATTENTION_NOTE}</div></div>
      <div className="flex-1 overflow-auto px-2 pb-3">
        {chats.map((chat) => {
          const active = chat.id === activeChatId;
          const editing = editingId === chat.id;
          return (
            <div key={chat.id} className={`group rounded-lg mb-1 border transition ${active ? "bg-[#111827] border-violet-500/40" : "bg-transparent border-transparent hover:bg-[#111827]/70 hover:border-[#2b3444]"}`}>
              <div className="flex items-center gap-1 p-2">
                <button onClick={() => onSelectChat(chat.id)} className="flex-1 min-w-0 text-left">
                  {editing ? <input value={editValue} onChange={(e) => setEditValue(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") saveRename(); if (e.key === "Escape") setEditingId(null); }} onClick={(e) => e.stopPropagation()} autoFocus className="w-full bg-[#0b0e14] border border-violet-500/40 rounded px-2 py-1 text-xs text-white outline-none" /> : <><p className="text-sm text-slate-200 truncate">{chat.title}</p><p className="text-[10px] text-slate-600 mt-0.5">{chat.messages.length} message{chat.messages.length === 1 ? "" : "s"}</p></>}
                </button>
                {editing ? <button onClick={saveRename} className="w-7 h-7 rounded hover:bg-white/5 text-green-400 flex items-center justify-center"><Check size={14} /></button> : <button onClick={() => startRename(chat)} className="w-7 h-7 rounded hover:bg-white/5 text-slate-500 hover:text-violet-300 opacity-0 group-hover:opacity-100 transition flex items-center justify-center" title="Rename"><Pencil size={13} /></button>}
                <button onClick={() => onDeleteChat(chat.id)} className="w-7 h-7 rounded hover:bg-red-500/10 text-slate-500 hover:text-red-400 opacity-0 group-hover:opacity-100 transition flex items-center justify-center" title="Delete"><Trash2 size={13} /></button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function loadChatsWithFreshDefault() {
  let saved = [];
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    if (Array.isArray(parsed)) {
      saved = parsed
        .filter((chat) => !(chat.title === "New chat" && (!chat.messages || chat.messages.length === 0)))
        .map((chat) => ({ ...chat, outputLanguage: chat.outputLanguage || "auto" }));
    }
  } catch {
    saved = [];
  }

  const fresh = createChat();
  return [fresh, ...saved];
}

function AIAssistant() {
  const [chats, setChats] = useState(loadChatsWithFreshDefault);
  const [activeChatId, setActiveChatId] = useState(null);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [showScrollBtn, setShowScrollBtn] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [preparedOpen, setPreparedOpen] = useState(false);
  const messagesEndRef = useRef(null);
  const textareaRef = useRef(null);
  const scrollAreaRef = useRef(null);
  const activeChat = chats.find((c) => c.id === activeChatId) || chats[0];

  useEffect(() => { if (!activeChatId && chats[0]?.id) setActiveChatId(chats[0].id); }, [activeChatId, chats]);
  useEffect(() => { localStorage.setItem(STORAGE_KEY, JSON.stringify(chats)); }, [chats]);
  useEffect(() => { if (activeChat?.id) localStorage.setItem(ACTIVE_CHAT_KEY, activeChat.id); }, [activeChat?.id]);
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    const minHeight = 34;
    const maxHeight = 126;
    el.style.height = "auto";
    const nextHeight = Math.min(Math.max(el.scrollHeight, minHeight), maxHeight);
    el.style.height = `${nextHeight}px`;
    el.style.overflowY = el.scrollHeight > maxHeight ? "auto" : "hidden";
  }, [input]);
  useEffect(() => { scrollToBottom(false); }, [activeChatId]);
  useEffect(() => { scrollToBottom(); }, [activeChat?.messages?.length, isLoading]);

  const updateActiveChat = (updater) => {
    setChats((prev) => prev.map((chat) => {
      if (chat.id !== activeChat.id) return chat;
      const updated = updater(chat);
      return { ...updated, updatedAt: new Date().toISOString() };
    }));
  };
  const addMessageToActiveChat = (message) => updateActiveChat((chat) => ({ ...chat, messages: [...chat.messages, message] }));
  const updateActiveChatLanguage = (language) => updateActiveChat((chat) => ({ ...chat, outputLanguage: language }));
  const scrollToBottom = (smooth = true) => messagesEndRef.current?.scrollIntoView({ behavior: smooth ? "smooth" : "auto" });
  const handleScroll = () => {
    const el = scrollAreaRef.current;
    if (!el) return;
    setShowScrollBtn(el.scrollHeight - el.scrollTop - el.clientHeight > 120);
  };
  const handleNewChat = () => { const chat = createChat(); setChats((prev) => [chat, ...prev]); setActiveChatId(chat.id); setInput(""); };
  const handleDeleteChat = (chatId) => {
    setChats((prev) => {
      const remaining = prev.filter((c) => c.id !== chatId);
      if (!remaining.length) { const fresh = createChat(); setActiveChatId(fresh.id); return [fresh]; }
      if (activeChatId === chatId) setActiveChatId(remaining[0].id);
      return remaining;
    });
  };
  const handleRenameChat = (chatId, title) => setChats((prev) => prev.map((chat) => chat.id === chatId ? { ...chat, title, updatedAt: new Date().toISOString() } : chat));

  const sendMessage = async (questionText) => {
    const text = (questionText || input).trim();
    if (!text || isLoading || !activeChat) return;
    const userMsg = { role: "user", content: text, time: formatTime() };
    const shouldAutoRename = activeChat.title === "New chat" && activeChat.messages.filter((m) => m.role === "user").length === 0;
    updateActiveChat((chat) => ({ ...chat, title: shouldAutoRename ? shortTitle(text) : chat.title, messages: [...chat.messages, userMsg] }));
    setInput("");
    setIsLoading(true);
    const outputLanguage = activeChat.outputLanguage || "auto";
    try {
      const res = await fetch(`${API_BASE}/aiassistant/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: text,
          use_qwen: true,
          session_id: activeChat.id,
          display_language: outputLanguage === "auto" ? null : outputLanguage,
          display_language_mode: outputLanguage,
          answer_language: outputLanguage,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) throw new Error(data.error || "Server error");
      addMessageToActiveChat({ role: "assistant", content: data.answer || "No answer returned.", intelligence: data.intelligence, topMatches: data.top_matches, ui: data.ui, time: formatTime() });
    } catch (err) {
      addMessageToActiveChat({ role: "assistant", content: err.message || "Something went wrong. Please try again.", error: true, time: formatTime() });
    } finally {
      setIsLoading(false);
    }
  };

  const handleKeyDown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); } };
  const hasMessages = Boolean(activeChat?.messages?.length);

  return (
    <div className="h-full bg-[#0b0e14] text-white flex overflow-hidden">
      <style>{`.ai-input-scrollbar::-webkit-scrollbar{width:0px;height:0px}.ai-input-scrollbar{scrollbar-width:none;-ms-overflow-style:none}`}</style>
      <ChatHistoryPanel chats={chats} activeChatId={activeChat?.id} onSelectChat={setActiveChatId} onNewChat={handleNewChat} onDeleteChat={handleDeleteChat} onRenameChat={handleRenameChat} collapsed={sidebarCollapsed} onToggle={() => setSidebarCollapsed((v) => !v)} onOpenPrepared={() => setPreparedOpen(true)} />
      <div className="flex-1 relative flex flex-col overflow-hidden">
        <div ref={scrollAreaRef} onScroll={handleScroll} className="flex-1 overflow-auto px-5 pt-5 pb-40">
          {!hasMessages ? (
            <div className="flex flex-col items-center">
              <div className="w-10 h-10 rounded-xl bg-violet-600/20 flex items-center justify-center text-violet-400 mb-4"><Sparkles size={22} /></div>
              <h1 className="text-3xl font-bold tracking-tight">AI Assistant</h1>
              <p className="text-slate-400 text-sm mt-3 text-center max-w-2xl">Ask questions, generate intelligence reports, retrieve incidents, and analyze operational data.</p>
              <div className="w-full max-w-6xl mt-6">
                <div className="flex items-center justify-between mb-4"><h2 className="text-slate-400 text-sm font-semibold">Try asking about:</h2><button onClick={() => setPreparedOpen(true)} className="flex items-center gap-2 bg-[#111827] border border-[#2b3444] hover:border-violet-500/50 rounded-lg px-3 py-2 text-xs font-semibold text-slate-200 hover:text-white transition"><BookOpen size={14} />Choose Prepared Questions</button></div>
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                  {SUGGESTED_QUESTIONS.map((q) => { const Icon = q.icon; return <button key={q.title} onClick={() => sendMessage(q.title)} className="bg-[#111827]/80 border border-[#2b3444] rounded-xl p-3 text-left hover:bg-[#1a1f29] hover:border-violet-500/50 transition group"><div className="flex gap-3"><div className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${q.color}`}><Icon size={18} /></div><div><h3 className="text-white text-sm font-semibold leading-snug group-hover:text-violet-300 transition">{q.title}</h3><p className="text-slate-400 text-xs mt-1 leading-relaxed">{q.desc}</p></div></div></button>; })}
                </div>
              </div>
            </div>
          ) : (
            <div className="max-w-5xl mx-auto w-full">
              {activeChat.messages.map((msg, i) => <MessageBubble key={i} msg={msg} />)}
              {isLoading && <TypingIndicator />}
              <div ref={messagesEndRef} />
            </div>
          )}
        </div>
        {showScrollBtn && <button onClick={() => scrollToBottom()} className="fixed bottom-32 right-8 z-40 w-9 h-9 bg-[#111827] border border-[#2b3444] rounded-full flex items-center justify-center text-slate-400 hover:text-white hover:border-violet-500/50 transition shadow-lg"><ChevronDown size={16} /></button>}
        <div className={`fixed bottom-4 z-50 px-6 transition-all ${sidebarCollapsed ? "left-[54px]" : "left-[280px]"} right-0`}>
          <div className="max-w-7xl mx-auto">
            <div className="bg-[#111827] border border-violet-500/70 rounded-xl p-2.5 shadow-lg shadow-violet-950/20">
              <textarea ref={textareaRef} value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={handleKeyDown} placeholder="Type your question here..." rows={1} className="ai-input-scrollbar w-full min-h-[34px] max-h-[126px] bg-transparent outline-none text-sm text-white placeholder:text-slate-500 resize-none leading-relaxed overflow-hidden px-1" />
              <div className="flex items-center justify-between pt-2">
                <div className="flex items-center gap-2">
                  <button onClick={() => setPreparedOpen(true)} className="flex items-center gap-2 text-slate-400 hover:text-violet-300 transition text-xs font-semibold" title="Choose prepared questions"><BookOpen size={16} />Prepared Questions</button>
                  <LanguageSelector value={activeChat?.outputLanguage || "auto"} onChange={updateActiveChatLanguage} />
                </div>
                <button onClick={() => sendMessage()} disabled={!input.trim() || isLoading} className="w-10 h-10 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-40 disabled:cursor-not-allowed transition flex items-center justify-center text-white" title="Send message">{isLoading ? <Loader2 size={16} className="animate-spin" /> : <Send size={18} />}</button>
              </div>
            </div>
            <div className="flex items-center justify-center gap-2 text-slate-500 text-xs mt-2"><ShieldCheck size={14} />AI responses may be inaccurate. Please verify important operational information.</div>
          </div>
        </div>
      </div>
      <PreparedQuestionsModal open={preparedOpen} onClose={() => setPreparedOpen(false)} onPick={(question) => sendMessage(question)} />
    </div>
  );
}

export default AIAssistant;
