export function theme(defaultTheme = "light") {
  const button = document.getElementById("theme");
  function apply(name) {
    document.documentElement.classList.toggle("dark", name === "dark");
    button.title = "Switch to " + (name === "dark" ? "light" : "dark") + " theme";
  }
  apply(localStorage.getItem("theme") || defaultTheme);
  button.onclick = () => {
    const next = document.documentElement.classList.contains("dark") ? "light" : "dark";
    apply(next);
    localStorage.setItem("theme", next);
  };
}
