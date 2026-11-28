from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence

from power_grid.connections import Connections
from power_grid.interfaces import (
    InterfacePlayerBoardBuildingHouses,
    InterfacePowerPlantMarketBuildingHouses,
    InterfaceTownsBuildingHouses,
)
from power_grid.player_power_plants import PlayerPowerPlants
from power_grid.power_plant import PowerPlant, PowerPlantNumber
from power_grid.simple_types import (
    PhaseStatus,
    PlayerColor,
    RequestError,
    Resource,
)


class SimplePlayerBoardFake(InterfacePlayerBoardBuildingHouses):
    def __init__(self, color: PlayerColor, money: int = 50) -> None:
        self.color = color
        self.money = money
        self.best_plant = 0
        self.connectable = 0
        self.raw_state: str | None = None
        self.next_error: RequestError | None = None
        self.history: list[tuple[str, object]] = []

    def best_power_plant_number(self) -> PowerPlantNumber:
        return PowerPlantNumber(self.best_plant)

    def outstanding_money(self) -> int:
        return self.money

    def spend_money(self, amount: int) -> None:
        self.money -= amount

    def number_of_connectable_cities(self) -> int:
        return self.connectable

    def buy_resources(
        self,
        resources: Sequence[Resource],
    ) -> RequestError | None:
        if self.next_error is not None:
            return self.next_error
        self.history.append(("buy", list(resources)))
        return None

    def use_power_plants(
        self,
        ppns: Sequence[PowerPlantNumber],
        resources_to_burn: Sequence[Resource],
    ) -> RequestError | None:
        if self.next_error is not None:
            return self.next_error
        self.history.append(
            ("use", ([ppn.number for ppn in ppns], list(resources_to_burn)))
        )
        return None

    def state(self) -> str:
        if self.raw_state is not None:
            return self.raw_state
        return json.dumps({"color": self.color.name, "money": self.money})


class FakeAuctionPhase:
    def __init__(
        self,
        on_start: Callable[[Sequence[PlayerColor]], None] | None = None,
        state_str: str = '{"phase": "auction"}',
    ) -> None:
        self._on_start = on_start
        self.started_orders: list[list[PlayerColor]] = []
        self.calls: list[tuple[str, object]] = []
        self.next_result: PhaseStatus | RequestError = (
            PhaseStatus.PHASE_CONTINUES
        )
        self.state_str = state_str

    def start_phase(self, player_order: Sequence[PlayerColor]) -> None:
        self.started_orders.append(list(player_order))
        if self._on_start is not None:
            self._on_start(player_order)

    def select_power_plant_to_bid(
        self,
        player: PlayerColor,
        ppn: PowerPlantNumber,
        first_bid: int,
    ) -> PhaseStatus | RequestError:
        self.calls.append(("select", (player, ppn.number, first_bid)))
        return self.next_result

    def do_not_want_power_plant(
        self,
        player: PlayerColor,
    ) -> PhaseStatus | RequestError:
        self.calls.append(("do_not_want", player))
        return self.next_result

    def bid_for_current_power_plant(
        self,
        player: PlayerColor,
        bid: int,
    ) -> PhaseStatus | RequestError:
        self.calls.append(("bid", (player, bid)))
        return self.next_result

    def do_not_bid_for_current_power_plant(
        self,
        player: PlayerColor,
    ) -> PhaseStatus | RequestError:
        self.calls.append(("do_not_bid", player))
        return self.next_result

    def remove_power_plant(
        self,
        player: PlayerColor,
        ppn: PowerPlantNumber,
        resources: Sequence[Resource],
    ) -> PhaseStatus | RequestError:
        self.calls.append(("remove", (player, ppn.number, list(resources))))
        return self.next_result

    def get_state(self) -> str:
        return self.state_str


class FakePowerPlantMarket(InterfacePowerPlantMarketBuildingHouses):
    def __init__(self) -> None:
        self.step3_ready = False
        self.prepare_calls = 0
        self.removed_thresholds: list[int] = []
        self.step_events: list[str] = []

    def is_step3_start(self) -> bool:
        return self.step3_ready

    def prepare_next_turn(self) -> None:
        self.prepare_calls += 1

    def remove_power_plants_cheaper_than(self, value: int) -> None:
        self.removed_thresholds.append(value)

    def start_step2(self) -> None:
        self.step_events.append("step2")

    def start_step3(self) -> None:
        self.step_events.append("step3")
        self.step3_ready = False


class FakeResourceMarket:
    def __init__(
        self,
        prices: Mapping[Resource, int] | None = None,
        unavailable: set[Resource] | None = None,
    ) -> None:
        self._prices: dict[Resource, int] = (
            dict(prices) if prices is not None else {}
        )
        self._unavailable: set[Resource] = (
            set(unavailable) if unavailable is not None else set()
        )
        self.refill_calls = 0
        self.raw_state = '{"coal": 0}'
        self.taken: list[list[Resource]] = []

    def refill(self) -> None:
        self.refill_calls += 1

    def get_price(self, desired: list[Resource]) -> int | None:
        if any(res in self._unavailable for res in desired):
            return None
        return sum(self._prices.get(res, 1) for res in desired)

    def take_resources(self, resources: list[Resource]) -> None:
        self.taken.append(list(resources))

    def start_step2(self) -> None:
        pass

    def start_step3(self) -> None:
        pass

    def to_string(self) -> str:
        return self.raw_state


class FakeResourcePool:
    def __init__(self) -> None:
        self.returned: list[list[Resource]] = []

    def put_resources(self, resources: list[Resource]) -> None:
        self.returned.append(list(resources))


class FakeTowns(InterfaceTownsBuildingHouses):
    def __init__(
        self,
        connections: Connections | None = None,
        house_cost: int = 10,
    ) -> None:
        self._connections = connections
        self._house_cost = house_cost
        self._owned_towns: dict[PlayerColor, list[str]] = {}
        self._counts: dict[PlayerColor, int] = {}
        self.step = 1
        self.step_events: list[str] = []

    def set_house_count(self, player: PlayerColor, count: int) -> None:
        self._counts[player] = count

    def get_number_of_houses(self, player: PlayerColor) -> int:
        return self._counts.get(player, 0)

    def get_max_number_of_houses(self) -> int:
        return max(self._counts.values(), default=0)

    def buy_houses(
        self,
        player: PlayerColor,
        town_names: Sequence[str],
        max_money: int,
    ) -> int | RequestError:
        requested = list(town_names)
        if not requested:
            return 0
        owned = self._owned_towns.setdefault(player, [])
        conn_cost = (
            self._connections.calculate_connecting_cost(owned, requested)
            if self._connections is not None
            else 0
        )
        total = conn_cost + len(requested) * self._house_cost
        if total > max_money:
            return RequestError("Insufficient money")
        owned.extend(requested)
        self._counts[player] = self._counts.get(player, 0) + len(requested)
        return total

    def start_step2(self) -> None:
        self.step = 2
        self.step_events.append("step2")

    def start_step3(self) -> None:
        self.step = 3
        self.step_events.append("step3")


class FakePlayerPowerPlants:
    def __init__(
        self,
        plants: Sequence[PowerPlant] = (),
        max_plants: int = 3,
    ) -> None:
        self._delegate = PlayerPowerPlants(plants, max_plants=max_plants)

    @property
    def power_plants(self) -> list[PowerPlant]:
        return self._delegate.power_plants

    def best_power_plant(self) -> PowerPlantNumber:
        return self._delegate.best_power_plant()

    def receive_power_plant(self, power_plant: PowerPlant) -> bool:
        return self._delegate.receive_power_plant(power_plant)

    def remove_power_plant(
        self,
        ppn: PowerPlantNumber,
        new_resources: Sequence[Resource],
    ) -> RequestError | None:
        return self._delegate.remove_power_plant(ppn, list(new_resources))

    def number_of_connectable_cities(
        self,
        resources: Sequence[Resource],
    ) -> int:
        return self._delegate.number_of_connectable_cities(list(resources))

    def can_store_resources(self, resources: Sequence[Resource]) -> bool:
        return self._delegate.can_store_resources(list(resources))

    def use_power_plant(
        self,
        ppns: Sequence[PowerPlantNumber],
        resources_to_burn: Sequence[Resource],
    ) -> int | RequestError:
        return self._delegate.use_power_plant(
            list(ppns), list(resources_to_burn)
        )
