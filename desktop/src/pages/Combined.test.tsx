import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const m = vi.hoisted(() => ({
  skillPacks: vi.fn(),
  skillPack: vi.fn(),
  prompts: vi.fn(),
  mcpServers: vi.fn(),
  mcpPresets: vi.fn(),
  mcpAddPreset: vi.fn(),
  mcpDoctor: vi.fn(),
  mcpEnabled: vi.fn(),
  mcpImport: vi.fn(),
  mcpRemove: vi.fn(),
}));
vi.mock("../api", () => ({ api: m }));

import { Skills } from "./Skills";
import { Prompts } from "./Prompts";
import { McpServers } from "./McpServers";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  localStorage.clear();
});

describe("Skills page", () => {
  it("groups skills by pack and opens one", async () => {
    m.skillPacks.mockResolvedValue({
      skills: [{ name: "caveman", description: "Terse voice", pack: "caveman", pack_title: "Caveman", by: "Julius Brussee",
        license: "Apache-2.0", source: "https://github.com/JuliusBrussee/caveman", trust: "bundled", user_only: false, files: [], warnings: [] }],
      packs: { caveman: { title: "Caveman", by: "Julius Brussee", license: "Apache-2.0", url: "" } },
      user_dir: "/home/me/.atlas/skills",
      problems: [],
    });
    m.skillPack.mockResolvedValue({ name: "caveman", description: "", pack: "caveman", license: "Apache-2.0", source: "x", body: "# caveman body" });
    render(<Skills />);
    await waitFor(() => expect(screen.getByTestId("pack-caveman")).toBeTruthy());
    fireEvent.click(screen.getByText("caveman"));
    await waitFor(() => expect(screen.getByText("# caveman body")).toBeTruthy());
  });
});

describe("Prompt library", () => {
  it("hands a prompt to Home and keeps favourites", async () => {
    m.prompts.mockResolvedValue([{ category: "Everyday", prompts: [{ text: "Weather in [city]?", placeholders: ["city"] }] }]);
    const onUse = vi.fn();
    render(<Prompts onUse={onUse} />);
    await waitFor(() => expect(screen.getByText("Weather in [city]?")).toBeTruthy());
    fireEvent.click(screen.getByText("Use"));
    expect(onUse).toHaveBeenCalledWith("Weather in [city]?");
    fireEvent.click(screen.getByLabelText("Add favourite"));
    expect(JSON.parse(localStorage.getItem("atlas.prompts.favs") ?? "[]")).toEqual(["Weather in [city]?"]);
  });
});

describe("MCP servers", () => {
  const listed = {
    servers: [{ name: "docs", transport: "http", url: "https://mcp.example.com/mcp", headers: [], toolFilter: { include: ["search", "read_*"], exclude: [] } }],
    file: "/x/mcp_servers.json",
  };

  it("shows the filter, runs doctor, and adds the OpenClaw preset with a hidden token field", async () => {
    m.mcpServers.mockResolvedValue(listed);
    m.mcpPresets.mockResolvedValue([{ id: "openclaw", name: "OpenClaw", about: "Ask your OpenClaw agent",
      fields: [{ key: "url", label: "Gateway address", default: "http://127.0.0.1:18789" }, { key: "token", label: "Gateway token", secret: true }] }]);
    m.mcpDoctor.mockResolvedValue({ name: "docs", ok: true, checks: [{ check: "address", ok: true, detail: "https" }] });
    m.mcpAddPreset.mockResolvedValue(listed);
    render(<McpServers />);
    await waitFor(() => expect(screen.getByTestId("mcp-docs")).toBeTruthy());
    expect(screen.getByText(/Only: search, read_\*/)).toBeTruthy();

    fireEvent.click(screen.getByText("Doctor"));
    await waitFor(() => expect(screen.getByTestId("doctor-docs").textContent).toContain("address: https"));
    expect(m.mcpDoctor).toHaveBeenCalledWith("docs", false);

    fireEvent.click(screen.getByText("OpenClaw"));
    const token = screen.getByLabelText("Gateway token") as HTMLInputElement;
    expect(token.type).toBe("password");
    fireEvent.change(token, { target: { value: "secret-token" } });
    fireEvent.click(screen.getByText("Add OpenClaw"));
    await waitFor(() => expect(m.mcpAddPreset).toHaveBeenCalledWith("openclaw", { url: "http://127.0.0.1:18789", token: "secret-token" }));
  });

  it("asks before a probe, since a local server's program starts", async () => {
    m.mcpServers.mockResolvedValue(listed);
    m.mcpPresets.mockResolvedValue([]);
    const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<McpServers />);
    await waitFor(() => expect(screen.getByTestId("mcp-docs")).toBeTruthy());
    fireEvent.click(screen.getByText("Probe"));
    await waitFor(() => expect(ask).toHaveBeenCalled());
    expect(m.mcpDoctor).not.toHaveBeenCalled();
    ask.mockRestore();
  });
});
