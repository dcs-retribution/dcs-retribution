import { LatLng } from "leaflet";
import { useState, type CSSProperties } from "react";
import { useMap, useMapEvents } from "react-leaflet";

import { useOpenNewSearchAreaPackageDialogMutation } from "../../api/_liberationApi";
import "./SearchAreaCreationMenu.css";

type RtkQueryError = {
  status?: number;
  data?: { detail?: string };
};

type MenuAnchor = {
  latlng: LatLng;
  containerPoint: { x: number; y: number };
};

const MENU_WIDTH = 300;
const MENU_HEIGHT = 132;
const EDGE_GAP = 8;

// Map background right-click menu for placing search areas. Both roles are
// offered regardless of the fog setting; the box size is chosen by the
// server from the selected role.
export default function SearchAreaCreationMenu() {
  const map = useMap();
  const [anchor, setAnchor] = useState<MenuAnchor | null>(null);
  const [createPackage] = useOpenNewSearchAreaPackageDialogMutation();

  useMapEvents({
    contextmenu: (event) => {
      setAnchor({
        latlng: event.latlng,
        containerPoint: event.containerPoint,
      });
    },
  });

  if (anchor === null) {
    return null;
  }

  const createSearchArea = async (role: string) => {
    try {
      await createPackage({
        role,
        lat: anchor.latlng.lat,
        lng: anchor.latlng.lng,
      }).unwrap();
      setAnchor(null);
    } catch (error) {
      const detail =
        (error as RtkQueryError)?.data?.detail ??
        "Failed to create search area.";
      window.alert(detail);
    }
  };

  const size = map.getSize();
  const left = Math.max(
    EDGE_GAP,
    Math.min(anchor.containerPoint.x, size.x - MENU_WIDTH - EDGE_GAP)
  );
  const top = Math.max(
    EDGE_GAP,
    Math.min(anchor.containerPoint.y, size.y - MENU_HEIGHT - EDGE_GAP)
  );
  const positionStyle: CSSProperties = { left, top };

  return (
    <div
      className="search-area-creation-menu"
      data-testid="search-area-creation-menu"
      style={positionStyle}
      role="menu"
      aria-label="Create search area"
    >
      <button role="menuitem" onClick={() => void createSearchArea("Recon")}>
        New Recon search area (100 &times; 100 NM)
      </button>
      <button role="menuitem" onClick={() => void createSearchArea("KICAS")}>
        New KICAS search area (50 &times; 50 NM)
      </button>
      <button role="menuitem" onClick={() => setAnchor(null)}>Cancel</button>
    </div>
  );
}
