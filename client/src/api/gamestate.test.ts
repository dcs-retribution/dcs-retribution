import backend from "./backend";
import reloadGameState from "./gamestate";
import { gameLoaded, gameUnloaded } from "./actions";
import { handleStreamedEvents } from "./eventstream";
import type { Game } from "./_liberationApi";

jest.mock("./backend", () => ({
  __esModule: true,
  default: { get: jest.fn() },
}));

type Deferred<T> = {
  promise: Promise<T>;
  resolve: (value: T) => void;
};

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function emptyEvents(overrides: Record<string, unknown> = {}) {
  return {
    updated_flight_positions: {}, new_combats: [], updated_combats: [],
    ended_combats: [], navmesh_updates: [], updated_unculled_zones: [],
    threat_zones_updated: [], new_flights: [], updated_flights: [],
    deleted_flights: [], selected_flight: null, deselected_flight: false,
    updated_front_lines: [], deleted_front_lines: [], updated_tgos: [],
    updated_control_points: [], updated_iads: [], deleted_iads: [],
    updated_supply_routes: [], reset_on_map_center: null, game_unloaded: false,
    new_turn: false, refresh_game_state: false, ...overrides,
  } as any;
}

describe("reloadGameState", () => {
  it("does not unload the game when the request is rejected", async () => {
    (backend.get as jest.Mock).mockRejectedValueOnce(new Error("offline"));
    const dispatch = jest.fn();

    reloadGameState(dispatch);
    await Promise.resolve();
    await Promise.resolve();

    expect(dispatch).not.toHaveBeenCalled();
  });

  it("unloads the game when a successful response has no game", async () => {
    (backend.get as jest.Mock).mockResolvedValueOnce({ data: null });
    const dispatch = jest.fn();

    reloadGameState(dispatch);
    await Promise.resolve();
    await Promise.resolve();

    const { gameUnloaded } = require("./actions");
    expect(dispatch).toHaveBeenCalledWith(gameUnloaded());
  });

  it("invalidates the old projection when an explicit refresh fails and recovers later", async () => {
    const recoveredGame: Game = {
      control_points: [], tgos: [], supply_routes: [], front_lines: [], flights: [],
      iads_network: { advanced: false, connections: [] },
      threat_zones: {
        blue: { full: [], aircraft: [], air_defenses: [], radar_sams: [] },
        red: { full: [], aircraft: [], air_defenses: [], radar_sams: [] },
      },
      navmeshes: { blue: { polys: [] }, red: { polys: [] } },
      map_center: { lat: 5, lng: 6 }, unculled_zones: [],
      map_zones: { inclusion: [], exclusion: [], sea: [] },
    };
    (backend.get as jest.Mock)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ data: recoveredGame });
    const dispatch = jest.fn();
    const events = emptyEvents({ refresh_game_state: true });

    handleStreamedEvents(dispatch, events);
    await Promise.resolve();
    await Promise.resolve();

    expect(dispatch).toHaveBeenCalledWith(gameUnloaded());

    handleStreamedEvents(dispatch, emptyEvents({ refresh_game_state: true }));
    await Promise.resolve();
    await Promise.resolve();

    expect(dispatch).toHaveBeenLastCalledWith(
      gameLoaded({ ...recoveredGame, map_center: undefined })
    );
  });

  it("does not restore a pending game response after game_unloaded", async () => {
    const request = deferred<any>();
    (backend.get as jest.Mock).mockReturnValueOnce(request.promise);
    const dispatch = jest.fn();
    const events = emptyEvents({ refresh_game_state: true });

    handleStreamedEvents(dispatch, events);
    handleStreamedEvents(dispatch, emptyEvents({ game_unloaded: true }));
    request.resolve({ data: { tgos: [], map_center: { lat: 5, lng: 6 } } });
    await Promise.resolve();
    await Promise.resolve();

    expect(dispatch).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith(gameUnloaded());
  });

  it("ignores an older response that finishes after rapid settings changes", async () => {
    const requests = [deferred<any>(), deferred<any>(), deferred<any>()];
    (backend.get as jest.Mock)
      .mockReturnValueOnce(requests[0].promise)
      .mockReturnValueOnce(requests[1].promise)
      .mockReturnValueOnce(requests[2].promise);
    const dispatch = jest.fn();

    // Model the setting being toggled on, off, then on again. Each publication
    // requests a complete state projection.
    reloadGameState(dispatch, true);
    reloadGameState(dispatch, true);
    reloadGameState(dispatch, true);

    const latestGame: Game = {
      control_points: [],
      tgos: [{
        id: "latest",
        name: "Latest",
        control_point_name: "",
        category: "",
        blue: true,
        position: { lat: 3, lng: 3 },
        units: [],
        threat_ranges: [],
        detection_ranges: [],
        dead: false,
        sidc: "",
        mobile: false,
      }],
      supply_routes: [],
      front_lines: [],
      flights: [],
      iads_network: { advanced: false, connections: [] },
      threat_zones: {
        blue: { full: [], aircraft: [], air_defenses: [], radar_sams: [] },
        red: { full: [], aircraft: [], air_defenses: [], radar_sams: [] },
      },
      navmeshes: { blue: { polys: [] }, red: { polys: [] } },
      map_center: { lat: 3, lng: 3 },
      unculled_zones: [],
      map_zones: { inclusion: [], exclusion: [], sea: [] },
    };
    requests[2].resolve({ data: latestGame });
    await Promise.resolve();
    await Promise.resolve();

    requests[0].resolve({
      data: { map_center: { lat: 1, lng: 1 }, tgos: [{ id: "stale" }] },
    });
    requests[1].resolve({ data: { map_center: { lat: 2, lng: 2 }, tgos: [] } });
    await Promise.resolve();
    await Promise.resolve();

    expect(dispatch).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith(
      gameLoaded({ ...latestGame, map_center: undefined })
    );
  });
});
