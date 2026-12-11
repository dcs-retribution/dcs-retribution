import { act, fireEvent, screen, waitForElementToBeRemoved } from "@testing-library/react";
import { renderWithProviders } from "../../testutils";
import SearchAreaCreationMenu from "./SearchAreaCreationMenu";

const mockUseMapEvents = jest.fn();
const mockCreatePackage = jest.fn();
const mockMap = { getSize: () => ({ x: 500, y: 400 }) };

jest.mock("react-leaflet", () => ({
  useMap: () => mockMap,
  useMapEvents: (handlers: Record<string, (event: any) => void>) =>
    mockUseMapEvents(handlers),
}));

jest.mock("../../api/_liberationApi", () => ({
  useOpenNewSearchAreaPackageDialogMutation: () => [mockCreatePackage],
}));

describe("SearchAreaCreationMenu", () => {
  beforeEach(() => {
    mockUseMapEvents.mockClear();
    mockCreatePackage.mockReset();
    mockCreatePackage.mockReturnValue({ unwrap: () => Promise.resolve() });
  });

  it("shows role choices at the click and sends the clicked geographic center", async () => {
    const { rerender } = renderWithProviders(<SearchAreaCreationMenu />);
    const handlers = mockUseMapEvents.mock.calls[0][0];
    act(() => {
      handlers.contextmenu({
        latlng: { lat: 32.794, lng: 34.989 },
        containerPoint: { x: 120, y: 90 },
      });
    });
    rerender(<SearchAreaCreationMenu />);

    const menu = screen.getByRole("menu", { name: "Create search area" });
    expect(menu).toHaveStyle({ left: "120px", top: "90px" });
    expect(screen.getByRole("menuitem", { name: /Recon.*100 × 100 NM/ })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /KICAS.*50 × 50 NM/ })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("menuitem", { name: /Recon/ }));
    expect(mockCreatePackage).toHaveBeenCalledWith({
      role: "Recon",
      lat: 32.794,
      lng: 34.989,
    });
    await waitForElementToBeRemoved(menu);
  });

  it("clamps display position near map edges without changing the clicked center", async () => {
    const { rerender } = renderWithProviders(<SearchAreaCreationMenu />);
    const handlers = mockUseMapEvents.mock.calls[0][0];
    act(() => {
      handlers.contextmenu({
        latlng: { lat: 33, lng: 36 },
        containerPoint: { x: 490, y: 390 },
      });
    });
    rerender(<SearchAreaCreationMenu />);

    expect(screen.getByRole("menu")).toHaveStyle({ left: "192px", top: "260px" });
    const menu = screen.getByRole("menu");
    fireEvent.click(screen.getByRole("menuitem", { name: /KICAS/ }));
    expect(mockCreatePackage).toHaveBeenCalledWith({
      role: "KICAS",
      lat: 33,
      lng: 36,
    });
    await waitForElementToBeRemoved(menu);
  });

  it("closes when Cancel is selected", () => {
    const { rerender } = renderWithProviders(<SearchAreaCreationMenu />);
    const handlers = mockUseMapEvents.mock.calls[0][0];
    act(() => {
      handlers.contextmenu({
        latlng: { lat: 32, lng: 35 },
        containerPoint: { x: 10, y: 10 },
      });
    });
    rerender(<SearchAreaCreationMenu />);

    fireEvent.click(screen.getByRole("menuitem", { name: "Cancel" }));
    rerender(<SearchAreaCreationMenu />);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });
});
