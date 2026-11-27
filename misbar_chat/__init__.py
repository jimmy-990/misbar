"""مساعد مِسبار: the MISBAR chatbot (modular, independent of misbar_ai / misbar_core).

  persona.md   system persona (edit freely, keep the fixed rules)
  config.py    settings from environment / .env (GROQ_API_KEY, CHAT_MODEL, ...)
  llm.py       Groq client (OpenAI-compatible chat completions, standard library only)
  tools.py     the chatbot's tools: thin wrappers over the existing /api/ai/* and /api/reports/* routes,
               run with the logged-in user's own permissions
  knowledge.py search over the knowledge/ folder (md, txt, pdf)
  agent.py     the tool-calling loop, quick actions, offline fallback
  pdf.py       downloadable Arabic PDFs (report, notice draft, monthly, incident)
  routes.py    HTTP endpoints: POST /api/chat, POST /api/chat/pdf, GET /api/chat/status

The chatbot never computes numbers itself: every number comes from the existing MISBAR endpoints.
"""
