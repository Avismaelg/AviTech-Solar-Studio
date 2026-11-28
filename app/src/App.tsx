import { useEffect, useState } from "react";
import "./App.css";
import { ProjectDetail } from "./views/ProjectDetail";
import { ProjectList } from "./views/ProjectList";

type Theme = "light" | "dark";

function initialTheme(): Theme {
  const stored = localStorage.getItem("ases-theme");
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export default function App() {
  const [projectId, setProjectId] = useState<string>();
  const [theme, setTheme] = useState<Theme>(initialTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("ases-theme", theme);
  }, [theme]);

  return (
    <div className="app">
      <header className="topbar">
        <h1>AviTech Solar Engineering Studio</h1>
        <span className="prelim">Versión de desarrollo · resultados PRELIMINARES, no validados por revisor</span>
        <button className="secondary" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          Tema {theme === "dark" ? "claro" : "oscuro"}
        </button>
      </header>
      <main>
        {projectId ? (
          <ProjectDetail key={projectId} projectId={projectId} onBack={() => setProjectId(undefined)} onOpen={setProjectId} />
        ) : (
          <ProjectList onOpen={setProjectId} />
        )}
      </main>
    </div>
  );
}
