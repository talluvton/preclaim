import { ChatInterface } from "@/components/ChatInterface";

export default function Home() {
  return (
    <div className="flex h-dvh flex-col print:block print:h-auto">
      <header className="shrink-0 border-b border-slate-200 bg-white print:hidden">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 lg:px-6">
          <div>
            <h1 className="text-lg font-bold text-navy-900">הכנת כתב תביעה</h1>
            <p className="text-sm text-slate-500">
              הכנת טיוטת כתב תביעה לבית משפט לתביעות קטנות באמצעות בינה מלאכותית.
            </p>
          </div>
          <span className="shrink-0 text-xs text-slate-400">טיוטה בלבד, אינה ייעוץ משפטי</span>
        </div>
      </header>
      <main className="min-h-0 flex-1 print:block">
        <ChatInterface />
      </main>
    </div>
  );
}
