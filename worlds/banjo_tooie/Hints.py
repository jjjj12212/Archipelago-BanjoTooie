import re
from typing import List, Set, Union, TYPE_CHECKING
from dataclasses import dataclass
from BaseClasses import ItemClassification, Location, LocationProgressType, CollectionState, MultiWorld
from .Options import HintClarity, AddSignpostHintsToArchipelagoHints
from .Items import moves_table, bk_moves_table, progressive_ability_table
from .Locations import all_location_table
from .Names import locationName
if TYPE_CHECKING:
    from . import BanjoTooieWorld

TOTAL_HINTS = 61

SLOW_LOCATION_NAMES = [
    locationName.JINJOGM1,
    locationName.JINJOGI3,
    locationName.JINJOGI5,
    locationName.JIGGYMT1,
    locationName.JIGGYMT5,
    locationName.JIGGYGM5,
    locationName.JIGGYMT3,
    locationName.JIGGYWW1,
    locationName.JIGGYWW2,
    locationName.JIGGYWW3,
    locationName.JIGGYWW4,
    locationName.JIGGYWW5,
    locationName.JIGGYWW7,
    locationName.JIGGYWW8,
    locationName.JIGGYJR3,
    locationName.JIGGYJR4,
    locationName.JIGGYJR9,
    locationName.JIGGYTD3,
    locationName.JIGGYTD5,
    locationName.JIGGYTD6,
    locationName.JIGGYTD7,
    locationName.JIGGYGI1,
    locationName.JIGGYGI2,
    locationName.JIGGYGI3,
    locationName.JIGGYGI4,
    locationName.JIGGYGI6,
    locationName.JIGGYGI9,
    locationName.JIGGYHP1,
    locationName.JIGGYHP3,
    locationName.JIGGYHP5,
    locationName.JIGGYHP6,
    locationName.JIGGYHP7,
    locationName.JIGGYHP8,
    locationName.JIGGYHP9,
    locationName.JIGGYHP10,
    locationName.JIGGYCC2,
    locationName.JIGGYCC3,
    locationName.JIGGYCC4,
    locationName.JIGGYCC7,
    locationName.JIGGYIH5,
    locationName.JIGGYIH6,
    locationName.JIGGYIH7,
    locationName.JIGGYIH8,
    locationName.JIGGYIH9,
    locationName.GLOWBOMEG,
    locationName.HONEYCJR3,
    locationName.CHEATOGM1,
    locationName.CHEATOWW3,
    locationName.CHEATOJR1,
    locationName.CHEATOTL1,
    locationName.CHEATOGI3,
    locationName.CHEATOCC1,
    locationName.CHEATOCC2,
    locationName.CHEATOR3,
    locationName.CHEATOR4,
    locationName.CHEATOR5,
    locationName.HONEYBR4,
    locationName.HONEYBR5,
    locationName.SCRUT,
    locationName.SCRAT,
    locationName.GROGGY,
    locationName.GAMETTE,
    locationName.BETETTE,
    locationName.ALPHETTE,
    locationName.SKIVF1,
    locationName.SKIVF2,
    locationName.NESTGM15,
    locationName.NESTTL35,
    locationName.NESTGI50,
    locationName.NESTGI51,
    locationName.NESTGI52,
    locationName.NESTHP21,
    locationName.NESTHP22,
    locationName.SIGNCC2,
    locationName.WARPCK2,
]

@dataclass
class HintData:
    text: str  # The displayed text in the game.
    location_id: Union[int, None] = None
    location_player_id: Union[int, None] = None
    should_add_hint: bool = False


class Hint:

    submitted_cryptic_hinted_locations: Set[Location] = set()

    # For each locations tested, lists who CANNOT beat their seed without collecting the location.
    item_requirement_cache: dict[Location, List[int]] = {}

    final_state: CollectionState | None = None

    def __init__(self, world: "BanjoTooieWorld", location: Location):
        self.world = world
        self.location = location

    @staticmethod
    def submit_hinted_locations(hinted_locations: Set[Location]):
        Hint.submitted_cryptic_hinted_locations.update(hinted_locations)

    @staticmethod
    def compute_item_requirement_cache(world: "BanjoTooieWorld") -> None:
        # Since this function is complicated, and I think that some people would want this, let me explain it in plain English.

        # Core concept: calling CollectionState.sweep_for_advancements by passing locations that haven't been checked by the state in the
        # locations_checked parameter allows you to compute everything that is reachable without collecting those locations, effectively excluding them from the computation.

        # First, we apply the status of not required to any location that has an item that's not progression.
        # Then, while there's still locations that haven't been computed:
        #   Update a base state to the point where it reaches everything except everything that is locked behind the locations that haven't computed.
        #   Get the remaining locations that are currently reachable by the base state.
        #       Nothing reachable? The remaining locations are marked as not required, since they're unreachable locations.
        #   Split the reachable locations in batches of BATCH_SIZE locations. (Value gotten experimentally with seeds of 64 Tooies with max options, about 69k total locations.)
        #   For each batch:
        #       Create a copy of base state, and advance it, excluding only the locations from the current batch.
        #       For each location in current batch:
        #           Create a test state for that one location.
        #           Advance the test state, excluding only that one location.
        #           Note down every world id whose completion is locked by that location.
        #               Nobody's goal is locked by that location? The other hinted locations that are locked by that location are also not required.
        #       Update base state, allowing it to collect the locations in the batch.
        # At the very end, we have the base state has done sweep_for_advancements with no excluded locations. We save that state, so that we can determine
        #   which of the hinted locations are not reachable, so that we can say "lost" in the cryptic hint.

        MAIN_BATCH_SIZE = 200
        SPHERE_BATCH_SIZE = 25

        # In case of when everybody with cryptic hints has signpost_hints = 0
        if not Hint.submitted_cryptic_hinted_locations:
            return

        # Already computed by a previous world.
        if Hint.item_requirement_cache:
            return

        for location in {loc for loc in Hint.submitted_cryptic_hinted_locations if not loc.advancement}:
            Hint.item_requirement_cache[location] = []

        remaining_locations = {loc for loc in Hint.submitted_cryptic_hinted_locations if loc.advancement and loc not in Hint.item_requirement_cache}

        base_state = CollectionState(world.multiworld)
        base_state.sweep_for_advancements(checked_locations=base_state.locations_checked | remaining_locations)

        while remaining_locations:
            main_batch = {remaining_locations.pop() for _ in range(min(len(remaining_locations), MAIN_BATCH_SIZE))}

            main_batch_state = base_state.copy()

            while main_batch:
                main_batch_state.sweep_for_advancements(checked_locations=main_batch_state.locations_checked | main_batch)

                current_sphere_locations = {loc for loc in main_batch if main_batch_state.can_reach(loc)}

                if not current_sphere_locations:
                    # Remaining locations are unreachable, so not required.
                    for location in main_batch:
                        Hint.item_requirement_cache[location] = []
                    break
                for location in current_sphere_locations:
                    main_batch.remove(location)
                while current_sphere_locations:
                    sphere_batch = [current_sphere_locations.pop() for _ in range(min(len(current_sphere_locations), SPHERE_BATCH_SIZE))]

                    sphere_batch_state = main_batch_state.copy()
                    sphere_batch_state.sweep_for_advancements(checked_locations=main_batch_state.locations_checked | set(sphere_batch))
                    while sphere_batch:
                        # Useful print to see the progress!
                        # print(len(remaining_locations), len(main_batch), len(current_sphere_locations), len(sphere_batch))
                        loc = world.random.choice(sphere_batch)
                        sphere_batch.remove(loc)

                        test_state = sphere_batch_state.copy()
                        test_state.sweep_for_advancements(checked_locations=test_state.locations_checked | {loc})

                        Hint.item_requirement_cache[loc] = [player for player in world.multiworld.player_ids if not world.multiworld.has_beaten_game(test_state, player)]

                        # If collecting one location is not required, then everything that remains unreachable without collecting that location is also not required.
                        if not Hint.item_requirement_cache[loc]:
                            for unreachable in {location for location in remaining_locations if not test_state.can_reach(location)}:
                                remaining_locations.remove(unreachable)
                                Hint.item_requirement_cache[unreachable] = []

                            for unreachable in {location for location in main_batch if not test_state.can_reach(location)}:
                                main_batch.remove(unreachable)
                                Hint.item_requirement_cache[unreachable] = []

                    # We finished a sphere batch, so we update the main batch state by collecting the sphere batch.
                    main_batch_state.sweep_for_advancements(checked_locations=main_batch_state.locations_checked | remaining_locations | main_batch | current_sphere_locations)

            # We finished a main batch, so we update the base state for the next main batch.
            base_state.sweep_for_advancements(checked_locations=base_state.locations_checked | remaining_locations)
        # Save final state for lost hints
        Hint.final_state = base_state

    @staticmethod
    def is_last_cryptic_hint_world(world: "BanjoTooieWorld"):
        tooie_worlds: List[BanjoTooieWorld] = [
            tooie_world
            for tooie_world in world.multiworld.worlds.values()
            if tooie_world.game == world.game
        ]
        cryptic_hint_worlds = [
            tooie_world
            for tooie_world in tooie_worlds
            if tooie_world.options.hint_clarity.value == HintClarity.option_cryptic
        ]
        return cryptic_hint_worlds[-1] == world

    # TODO: have some fun with Grunty's rhymes here
    @property
    def hint_data(self) -> HintData:
        if self.world.options.hint_clarity.value == HintClarity.option_clear:
            text = self.__clear_hint_text
        else:
            text = self.__cryptic_hint_text

        return HintData(text, self.location.address, self.location.player, self.__should_add_hint)

    @property
    def one_of_a_kind(self) -> bool:
        if not self.location.item.advancement:
            return False

        count = 0
        for item in self.world.multiworld.itempool:
            if item.player == self.location.player and item.name == self.location.item.name:
                count += 1
                if count > 1:
                    return False
        return count == 1

    def __format_accessibility(self) -> str:
        return "" if Hint.final_state.can_reach(self.location) else "lost "

    @property
    def __is_progression_useful(self) -> bool:
        classification = self.location.item.classification
        return (
            ItemClassification.progression in classification
            and ItemClassification.useful in classification
        )

    def __truly(self) -> str:
        return "truly " if self.__is_progression_useful else ""

    def __format_location(self, capitalize: bool) -> str:
        if self.location.player == self.world.player:
            return f"{'Your' if capitalize else 'your'} {self.location.name}"

        return f"{Hint.__player_id_to_name(self.world, self.location.player)}'s {Hint.__sanitize_text(self.location.name)}"

    def __format_item(self, capitalize: bool) -> str:
        if self.location.item.player == self.world.player:
            return f"{'Your' if capitalize else 'your'} {Hint.__sanitize_text(self.location.item.name)}"

        return f"{Hint.__player_id_to_name(self.world, self.location.item.player)}'s {Hint.__sanitize_text(self.location.item.name)}"

    @property
    def __clear_hint_text(self) -> str:
        return f"{self.__format_location(capitalize=True)} has {self.__format_item(capitalize=False)}."

    @property
    def __cryptic_hint_text(self) -> str:
        formatted_location = self.__format_location(capitalize=True)
        formatted_accessibility = self.__format_accessibility()
        truly = self.__truly()
        item_classification = self.location.item.classification
        if self.location.item.advancement:
            if self.world.player in Hint.item_requirement_cache[self.location]:
                return f"{formatted_location} is on the Wahay of the Duo."
            if Hint.item_requirement_cache[self.location]:
                return f"{formatted_location} is on the Wahay of the Archipelago."
            if self.one_of_a_kind:
                return f"{formatted_location} has a {formatted_accessibility}{truly}legendary one-of-a-kind item."
            if ItemClassification.skip_balancing in item_classification \
                or ItemClassification.deprioritized in item_classification:
                return f"{formatted_location} has a {formatted_accessibility}great item."
            if ItemClassification.progression in item_classification:
                return f"{formatted_location} has a {formatted_accessibility}{truly}wonderful item."
        if self.location.item.classification == ItemClassification.useful:
            return f"{formatted_location} has a {formatted_accessibility}good item."
        if self.location.item.classification == ItemClassification.filler:
            return f"{formatted_location} has a {formatted_accessibility}useless item."
        if self.location.item.classification == ItemClassification.trap:
            return f"{formatted_location} has a {formatted_accessibility}bad item."

        # Not sure what actually fits in the remaining multi-flag classifications
        return f"{formatted_location} has a weiiiiiird item."

    @property
    def __should_add_hint(self) -> bool:
        hint_clarity = self.world.options.hint_clarity
        if hint_clarity == HintClarity.option_cryptic:
            return False

        ap_hinting = self.world.options.add_signpost_hints_to_ap

        if ap_hinting == AddSignpostHintsToArchipelagoHints.option_always:
            return True

        if ap_hinting == AddSignpostHintsToArchipelagoHints.option_progression:
            return self.location.item.advancement

        # option_never
        return False

    @staticmethod
    def __player_id_to_name(world: "BanjoTooieWorld", player: int) -> str:
        return Hint.__sanitize_text(world.multiworld.player_name[player])

    @staticmethod
    def __sanitize_text(text: str) -> str:
        N = 18
        text = text.replace('_', ' ')

        words = text.split()
        modified_words = []

        for word in words:
            if len(word) > N:
                # Try to split by PascalCase (uppercase letters within the word)
                split_by_pascal = re.sub(r'([a-z])([A-Z])', r'\1 \2', word)

                if word != split_by_pascal:
                    modified_words.append(split_by_pascal)
                else:
                    forced_split = ' '.join(word[i:i+N] for i in range(0, len(word), N))
                    modified_words.append(forced_split)
            else:
                modified_words.append(word)

        return ' '.join(modified_words)

def generate_hint_data(world: "BanjoTooieWorld"):

    if world.options.hint_clarity.value == HintClarity.option_cryptic:
        Hint.compute_item_requirement_cache(world)

    hint_data = [Hint(world, location).hint_data for location in world.hinted_locations]

    generate_joke_hints(world, hint_data)

    # Since these are static variables, we have to manually empty them.
    # Using del messes up with tests, so we're simply deleting the reference.
    if world.options.hint_clarity.value == HintClarity.option_cryptic:
        if Hint.is_last_cryptic_hint_world(world):
            Hint.item_requirement_cache = dict()
            Hint.submitted_cryptic_hinted_locations = set()
            Hint.final_state = None

    world.random.shuffle(hint_data)
    world.hints = dict(zip(get_signpost_location_ids(), hint_data))


def generate_joke_hints(world: "BanjoTooieWorld", hints: List[HintData]):
    # Fills the rest of the signposts with jokes.
    if len(hints) == TOTAL_HINTS:
        return
    generate_suggestion_hint(world, hints)
    generate_forced_joke_hint(world, hints)
    generate_generic_joke_hint(world, hints)


def generate_forced_joke_hint(world: "BanjoTooieWorld", hint_datas: List[HintData]):
    if len(hint_datas) == TOTAL_HINTS:
        return
    hint_datas.append(HintData(f"Sorry {world.player_name}, but we are not adding that feature in this game."))


def generate_generic_joke_hint(world: "BanjoTooieWorld", hint_datas: List[HintData]):
    selected_jokes = (world.random.choices([
        "A hint is what you want, but instead here's a taunt.",
        "This is an information signpost.",
        "This joke hint features no newline.",
        "Press \x86 to read this signpost.",  # That's the B button
        "Banjo-Kazooie: Grunty's Revenge is a collectathon that was released on the GBA.",
        "Did you know that Banjo-Kazooie had 2 mobile games? Me neither.",
        "After collecting all 9 black jinjos, enter their house for a happy sound.",
        "Made you look!",
        "Developer jjjj12212 was a good developer... until he got shot with an arrow in the knee.",

        # The following are quotes from other video games (or something inspired from them).
        "Thank you Banjo, but your hint is on another signpost!",
        "It's dangerous to go alone, read this!",
        "I like shorts! They're comfy and easy to wear!",
        "Press F to pay respects.",
        "Press \x86 to doubt.",
        "The sign is a lie",
        "When life gives you wood, don't make signs! Make life take the wood back! Get mad!",
    ], k=TOTAL_HINTS - len(hint_datas)))

    for joke in selected_jokes:
        hint_datas.append(HintData(joke))


def generate_suggestion_hint(world: "BanjoTooieWorld", hint_datas: List[HintData]):
    non_tooie_player_names = [
        world.player_name
        for world in world.multiworld.worlds.values()
        if world.game != "Banjo-Tooie"
    ]
    if not non_tooie_player_names:
        return
    hint = "You should suggest {} to try the Banjo-Tooie Randomizer.".format(
                world.random.choice(non_tooie_player_names)
            )
    hint_datas.append(HintData(hint))

def compute_item_requirement(world: "BanjoTooieWorld"):
    if not Hint.item_requirement_cache:
        Hint.compute_item_requirement_cache(world)


def determine_hintable_locations(multiworld: MultiWorld, game: str, fill_locations: list[Location]) -> None:
    for bt_world in multiworld.get_game_worlds(game):
        bt_world.hintable_locations = {
            location.name for location in fill_locations
            if location.player == bt_world.player
            and location.address is not None
            and location.progress_type != LocationProgressType.EXCLUDED
        }


def choose_hinted_locations(world: "BanjoTooieWorld"):
    choose_move_locations(world)
    choose_weighted_locations(world)

    if world.options.hint_clarity == HintClarity.option_cryptic:
        Hint.submit_hinted_locations(world.hinted_locations)


def get_slow_location_names(world: "BanjoTooieWorld") -> set[str]:
    slow_names = set(SLOW_LOCATION_NAMES)
    if world.options.randomize_bt_moves.value:
        sorted_silos = sorted(world.jamjars_siloname_costs.keys(), key=lambda name: world.jamjars_siloname_costs[name])
        for silo_name in sorted_silos[-6:]:
            slow_names.add(silo_name)
    return slow_names


def item_quality_weight(item_classification: ItemClassification) -> int:
    if ItemClassification.progression in item_classification and ItemClassification.useful in item_classification:
        return 20
    if ItemClassification.progression in item_classification and (
        ItemClassification.deprioritized in item_classification
        or ItemClassification.skip_balancing in item_classification
    ):
        return 5
    if ItemClassification.progression in item_classification:
        return 10
    if ItemClassification.useful in item_classification:
        return 3
    if ItemClassification.trap in item_classification:
        return 0.01 # Let's keep it a surprise!
    return 1


def location_quality_weight(weight: int, location: Location, slow_names: set[str]) -> int:
    if location.progress_type == LocationProgressType.PRIORITY:
        return 20
    if location.name in slow_names:
        return 10
    return weight


def location_weight(world: "BanjoTooieWorld", location: Location, slow_names: set[str]) -> float:
    weight = 1
    weight *= location_quality_weight(weight, location, slow_names)
    weight *= item_quality_weight(location.item.classification)
    return weight


def weighted_pick_locations(
    world: "BanjoTooieWorld",
    candidates: list[Location],
    slow_names: set[str],
    count: int,
) -> list[Location]:
    if count <= 0:
        return []

    weighted_candidates = [
        (location, location_weight(world, location, slow_names))
        for location in candidates
    ]
    weighted_candidates.sort(key=lambda pair: world.random.random() / pair[1])
    return [location for location, _ in weighted_candidates[:count]]


def choose_weighted_locations(world: "BanjoTooieWorld") -> None:
    target_count = world.options.signpost_hints.value
    if len(world.hinted_locations) >= target_count:
        return

    need = target_count - len(world.hinted_locations)
    slow_names = get_slow_location_names(world)

    candidates = [
        location for location in world.get_locations()
        if location not in world.hinted_locations
        and is_hint_eligible(world, location)
    ]
    world.hinted_locations.update(weighted_pick_locations(world, candidates, slow_names, need))


def choose_move_locations(world: "BanjoTooieWorld"):
    all_moves_names = []

    # We don't want BT moves to be hinted when they're in the vanilla location.
    if world.options.randomize_bt_moves.value:
        all_moves_names.extend(moves_table.keys())
    all_moves_names.extend(bk_moves_table.keys())
    all_moves_names.extend(progressive_ability_table.keys())

    all_move_locations = [
        location for location in get_player_hintable_locations(world)
        if location.item.name in all_moves_names and location.item.player == world.player
    ]
    world.random.shuffle(all_move_locations)

    for location in all_move_locations:
        if len(world.hinted_locations) < min(
            world.options.signpost_move_hints.value,
            world.options.signpost_hints.value
        ):
            world.hinted_locations.add(location)


def get_player_hintable_locations(world: "BanjoTooieWorld") -> List[Location]:
    return [
        location for location in world.get_locations()
        if is_hint_eligible(world, location)
    ]


def is_hint_eligible(world: "BanjoTooieWorld", location: Location) -> bool:
    return location.name in world.hintable_locations


def get_signpost_location_ids() -> List[int]:
    return [location_data.btid for location_data in all_location_table.values() if location_data.group == "Signpost"]
