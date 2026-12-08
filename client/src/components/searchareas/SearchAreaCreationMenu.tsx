import { LatLng } from "leaflet";
import { useState, type CSSProperties } from "react";
import { useMapEvents } from "react-leaflet";

import { useOpenNewSearchAreaPackageDialogMutation } from "../../api/_liberationApi";

type RtkQueryError = {
  status?: number;
  data?: { detail?: string };
};

type MenuAnchor = {
  latlng: LatLng;
  containerPoint: { x: number; y: number };
};

const menuStyle: CSSProperties = {
  position: "absolute",
  zIndex: 1200,
  display: "flex",
  flexDirection: "column",
  gap: "4px",
  padding: "8px",
  background: "white",
  border: "1px solid #444",
  borderRadius: "4px",
  boxShadow: "2px 2px 6px rgba(0, 0, 0, 0.4)",
};

// Map background right-click menu for placing search areas. Both roles are
// offered regardless of the fog setting; the box size is chosen by the
// server from the selected role.
export default function SearchAreaCreationMenu() {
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

  return (
    <div
      className="search-area-creation-menu"
      style={{
        ...menuStyle,
        left: anchor.containerPoint.x,
        top: anchor.containerPoint.y,
      }}
    >
      <button onClick={() => void createSearchArea("Recon")}>
        New Recon search area (100 &times; 100 NM)
      </button>
      <button onClick={() => void createSearchArea("KICAS")}>
        New KICAS search area (50 &times; 50 NM)
      </button>
      <button onClick={() => setAnchor(null)}>Cancel</button>
    </div>
  );
}
