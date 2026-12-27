import { useState } from "react";
import Sidebar from "@/components/Sidebar";

const KEY = "sidebar";

// Every signed-in page: the menu on the left, the page on the right. The menu can be folded
// down to its icons, which is remembered on this computer; small screens start folded.
export default function Shell({ children }) {
  const [folded, setFolded] = useState(() => {
    const saved = localStorage.getItem(KEY);
    return saved ? saved === "folded" : window.innerWidth < 1024;
  });
  const toggle = () => {
    localStorage.setItem(KEY, folded ? "open" : "folded");
    setFolded(!folded);
  };
  return (
    <div className="min-h-screen bg-background">
      <Sidebar folded={folded} onToggle={toggle} />
      <main className={`app-content min-h-screen transition-[margin] duration-200 motion-reduce:transition-none ${folded ? "ml-16" : "ml-64"}`}>
        <div className="mx-auto max-w-[90rem] px-4 py-6 sm:px-8 sm:py-8">
          <div className="fade-in">{children}</div>
        </div>
      </main>
    </div>
  );
}
