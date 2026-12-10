import { Tgo as TgoModel } from "../../api/liberationApi";
import SplitLines from "../splitlines/SplitLines";
import { Icon, Point } from "leaflet";
import ms from "milsymbol";
import { Tooltip } from "react-leaflet";

export function iconForTgo(tgo: TgoModel) {
  const symbol = new ms.Symbol(tgo.sidc, { size: 24 });
  return new Icon({
    iconUrl: symbol.toDataURL(),
    iconAnchor: new Point(symbol.getAnchor().x, symbol.getAnchor().y),
  });
}

export function TgoTooltip(props: { tgo: TgoModel }) {
  return (
    <Tooltip>
      {`${props.tgo.name} (${props.tgo.control_point_name})`}
      <br />
      <SplitLines items={props.tgo.units} />
      {props.tgo.intel_age_turns !== undefined && (
        <>
          <br />
          {`Intel: ${props.tgo.intel_age_turns} ${
            props.tgo.intel_age_turns === 1 ? "turn" : "turns"
          } old`}
        </>
      )}
      {props.tgo.health !== undefined && (
        <>
          <br />
          {`Health: ${capitalize(props.tgo.health)}`}
        </>
      )}
    </Tooltip>
  );
}

function capitalize(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
