# PreClaim frontend

Next.js (App Router), TypeScript, Tailwind CSS. Hebrew RTL chat interface for the
PreClaim interview agent.

```
npm install
npm run dev      # http://localhost:3000
npm run lint
npm run build
```

The backend must be running (see `backend/main.py`). Its URL comes from
`NEXT_PUBLIC_API_URL` (default `http://localhost:8000`, see `.env.example`).
