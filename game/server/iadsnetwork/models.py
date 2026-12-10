from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game import fog
from game.server.leaflet import LeafletPoint
from game.theater.player import Player
from game.theater.iadsnetwork.iadsnetwork import IadsNetworkNode, IadsNetwork

if TYPE_CHECKING:
    from game import Game


class IadsConnectionJs(BaseModel):
    id: UUID
    points: list[LeafletPoint]
    node: UUID
    connected: UUID
    active: bool
    blue: bool
    is_power: bool

    class Config:
        title = "IadsConnection"

    @staticmethod
    def connections_for_tgo(
        tgo_id: UUID, network: IadsNetwork
    ) -> list[IadsConnectionJs]:
        for node in network.nodes:
            if node.group.ground_object.id == tgo_id:
                return IadsConnectionJs.connections_for_node(node)
        return []

    @staticmethod
    def connections_for_tgo_in_game(
        tgo_id: UUID, network: IadsNetwork, game: Game | None
    ) -> list[IadsConnectionJs]:
        for node in network.nodes:
            if node.group.ground_object.id == tgo_id:
                return IadsConnectionJs.connections_for_node_in_game(node, game)
        return []

    @staticmethod
    def connections_for_node(network_node: IadsNetworkNode) -> list[IadsConnectionJs]:
        iads_connections = []
        tgo = network_node.group.ground_object
        for id, connection in network_node.connections.items():
            if connection.ground_object.is_friendly(Player.BLUE) != tgo.is_friendly(
                Player.BLUE
            ):
                continue  # Skip connections which are not from same coalition
            if tgo.is_friendly(Player.BLUE):
                blue = True
            elif tgo.is_friendly(Player.RED):
                blue = False
            else:
                continue  # Skip neutral
            iads_connections.append(
                IadsConnectionJs(
                    id=id,
                    points=[
                        tgo.position.latlng(),
                        connection.ground_object.position.latlng(),
                    ],
                    node=tgo.id,
                    connected=connection.ground_object.id,
                    active=(
                        network_node.group.alive_units > 0
                        and connection.alive_units > 0
                    ),
                    blue=blue,
                    is_power="power"
                    in [tgo.category, connection.ground_object.category],
                )
            )
        return iads_connections

    @staticmethod
    def connections_for_node_in_game(
        network_node: IadsNetworkNode, game: Game | None
    ) -> list[IadsConnectionJs]:
        """Player-facing IADS connections for one node.

        With campaign fog enabled, enemy connections are omitted. SiteIntel
        stores endpoint positions, but not dated topology or active state; using
        the live network would disclose unobserved composition and liveness.
        """
        connections = IadsConnectionJs.connections_for_node(network_node)
        if game is None or not fog.fog_enabled(game):
            return connections
        return [connection for connection in connections if connection.blue]


class IadsNetworkJs(BaseModel):
    advanced: bool
    connections: list[IadsConnectionJs]

    class Config:
        title = "IadsNetwork"

    @staticmethod
    def from_network(network: IadsNetwork, game: Game | None = None) -> IadsNetworkJs:
        iads_connections = []
        for connection in network.nodes:
            if not connection.group.iads_role.participate:
                continue  # Skip
            iads_connections.extend(
                IadsConnectionJs.connections_for_node_in_game(connection, game)
            )
        return IadsNetworkJs(
            advanced=network.advanced_iads, connections=iads_connections
        )
