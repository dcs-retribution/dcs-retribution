import { AppDispatch } from "../app/store";
import { gameLoaded, gameUnloaded } from "./actions";
import backend from "./backend";
import { Game } from "./liberationApi";

let latestGameStateRequest = 0;

export function unloadGameState(dispatch: AppDispatch) {
  latestGameStateRequest += 1;
  dispatch(gameUnloaded());
}

export default function reloadGameState(
  dispatch: AppDispatch,
  ignoreRecenter: boolean = false,
  invalidateOnFailure: boolean = false
) {
  const request = ++latestGameStateRequest;
  backend
    .get("/game")
    .catch((error) => {
      if (request === latestGameStateRequest) {
        console.log(`Error fetching game state: ${error}`);
      }
      return undefined;
    })
    .then((response) => {
      // A newer settings or turn refresh supersedes older responses, regardless
      // of the order in which the requests finish.
      if (request !== latestGameStateRequest) {
        return;
      }
      if (response === undefined) {
        if (invalidateOnFailure) {
          dispatch(gameUnloaded());
        }
        return;
      }
      if (response.data == null) {
        dispatch(gameUnloaded());
        return;
      }
      const game = response.data as Game;
      if (ignoreRecenter) {
        game.map_center = undefined;
      }
      dispatch(gameLoaded(game));
    });
}
