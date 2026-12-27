import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import Shell from "./Shell";

jest.mock("@/context/AuthContext", () => ({ useAuth: jest.fn() }));
jest.mock("@/lib/api", () => ({ api: { get: jest.fn() } }));
jest.mock("@/context/ThemeContext", () => ({ useTheme: () => ({ theme: "light", toggleTheme: jest.fn() }) }));

const width = window.innerWidth;
beforeEach(() => {
  localStorage.clear();
  window.innerWidth = 1440;
  useAuth.mockReturnValue({ user: { name: "Dev", role: "team_member" }, logout: jest.fn() });
  api.get.mockResolvedValue({ data: { todo: 3 } });
});
afterAll(() => { window.innerWidth = width; });
const show = () => render(<MemoryRouter><Shell><p>Page</p></Shell></MemoryRouter>);

test("folds to icons that keep their names, and stays folded next time", async () => {
  const user = userEvent.setup();
  const { unmount } = show();
  expect(screen.getByText("Programs")).toBeInTheDocument();
  await user.click(screen.getByTestId("sidebar-toggle"));
  expect(screen.queryByText("Programs")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Programs" })).toHaveAttribute("title", "Programs");
  expect(await screen.findByTestId("workspace-badge")).toHaveTextContent("3");
  unmount();
  show();
  await user.click(screen.getByRole("button", { name: "Open the menu" }));
  expect(screen.getByText("Programs")).toBeInTheDocument();
});

test("a small screen starts folded", () => {
  window.innerWidth = 800;
  show();
  expect(screen.getByRole("button", { name: "Open the menu" })).toBeInTheDocument();
});
