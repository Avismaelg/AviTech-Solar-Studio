import { useEffect, useState } from "react";
import "./App.css";
import { ProjectDetail } from "./views/ProjectDetail";
import { ProjectList } from "./views/ProjectList";
import { Catalog } from "./views/Catalog";

type Theme = "light" | "dark";

function initialTheme(): Theme {
  const stored = localStorage.getItem("ases-theme");
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export default function App() {
  const [projectId, setProjectId] = useState<string>();
  const [section, setSection] = useState<"projects" | "catalog">("projects");
  const [theme, setTheme] = useState<Theme>(initialTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("ases-theme", theme);
  }, [theme]);

  return (
    <div className="app">
      <header className="topbar">
        <h1>AviTech Solar Engineering Studio</h1>
        <nav className="mainnav">
          <button className={section === "projects" ? "tab active" : "tab"} onClick={() => setSection("projects")}>Proyectos</button>
          <button className={section === "catalog" ? "tab active" : "tab"} onClick={() => setSection("catalog")}>Catálogo</button>
        </nav>
        <span className="prelim">Versión de desarrollo · resultados PRELIMINARES, no validados por revisor</span>
        <button className="secondary" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          Tema {theme === "dark" ? "claro" : "oscuro"}
        </button>
      </header>
      <main>
        {section === "catalog" ? (
          <Catalog />
        ) : projectId ? (
          <ProjectDetail key={projectId} projectId={projectId} onBack={() => setProjectId(undefined)} onOpen={setProjectId} />
        ) : (
          <ProjectList onOpen={setProjectId} />
        )}
      </main>
    </div>
  );
}
