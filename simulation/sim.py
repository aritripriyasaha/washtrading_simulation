from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
import random
import logging
import os
import pathlib
import pickle
from tqdm import tqdm

thisdir = pathlib.Path(os.path.dirname(os.path.realpath(__file__)))


class Trust(Enum):
    TRUSTED = True
    UNTRUSTED = False


class SimDefaults(Enum):
    DEF_NUM_CHIPLET_MAN = 100
    DEF_NUM_CHIPLET_DIST = 1000
    DEF_NUM_IC_MAN = 100
    DEF_NUM_IC_DIST = 500
    DEF_NUM_END_USERS = 1
    DEF_NUM_TRUSTED_CONSORTIUMS = 2
    DEF_NUM_UNTRUSTED_CONSORTIUMS = 2
    DEF_NUM_ITERATIONS = 100000
    DEF_MIN_CHIPLETS_PER_IC = 2
    DEF_MAX_CHIPLETS_PER_IC = 16
    DEF_MAX_INTERMEDIARY_SALES = 3
    DEF_CHIPLET_COST = 100
    DEF_RESALE_MARKUP = 1.15
    DEF_IC_MAN_MARKUP = 1.40
    DEF_DEFECT_PROB = {
        Trust.TRUSTED: 0.001,
        Trust.UNTRUSTED: 0.01
    }
    DEF_ICM_FIND_DEFECT_PROB = 0.9  # Assume SI always detects defective ICs
    DEF_NUM_CHIPS_PER_TX_MIN = 10
    DEF_NUM_CHIPS_PER_TX_MAX = 100


class EntityType(Enum):
    CHIPLET_MANUFACTURER = 1
    CHIPLET_DISTRIBUTOR = 2
    IC_MANUFACTURER = 3
    IC_DISTRIBUTOR = 4
    END_USER = 5


@dataclass(frozen=True)
class Entity:
    name: str
    entity_type: EntityType
    consortium: str

    @property
    def trust(self):
        if self.consortium.startswith('t'):
            return Trust.TRUSTED
        return Trust.UNTRUSTED


class Reputation:
    def __init__(self):
        self.ideal_reputation: dict[int, float] = {0: 0}
        self.reputation: dict[int, float] = {0: 0}
        self.history = [(0, 'start', 0)]

    def penalize(self, n_iter: int, md_factor: float, ideal_reward_amount: int):
        amount = self.latest_rep*md_factor
        self.reputation[n_iter] = self.latest_rep-amount
        self.ideal_reputation[n_iter] = (
            self.latest_ideal_rep+ideal_reward_amount
        )
        self.history.append(
            (n_iter, 'penalize', md_factor, amount)
        )

    def reward(self, n_iter: int, amount: int):
        self.reputation[n_iter] = self.latest_rep+amount
        self.ideal_reputation[n_iter] = (
            self.latest_ideal_rep+amount
        )
        self.history.append(
            (n_iter, 'reward', amount)
        )

    @property
    def latest_iter(self):
        return self.history[-1][0]

    @property
    def latest_rep(self):
        return self.reputation[self.latest_iter]

    @property
    def latest_ideal_rep(self):
        return self.ideal_reputation[self.latest_iter]

    @property
    def normalized_reputation(self):
        return 1 if self.latest_ideal_rep == 0 else (
            self.latest_rep/self.latest_ideal_rep
        )


@dataclass
class SimCtx:
    num_chiplet_man: int = SimDefaults.DEF_NUM_CHIPLET_MAN.value
    num_chiplet_dist: int = SimDefaults.DEF_NUM_CHIPLET_DIST.value
    num_ic_man: int = SimDefaults.DEF_NUM_IC_MAN.value
    num_ic_dist: int = SimDefaults.DEF_NUM_IC_DIST.value
    num_end_users: int = SimDefaults.DEF_NUM_END_USERS.value
    num_trusted_consortiums: int = SimDefaults.DEF_NUM_TRUSTED_CONSORTIUMS.value
    num_untrusted_consortiums: int = SimDefaults.DEF_NUM_UNTRUSTED_CONSORTIUMS.value
    num_iterations: int = SimDefaults.DEF_NUM_ITERATIONS.value
    min_chiplets_per_ic: int = SimDefaults.DEF_MIN_CHIPLETS_PER_IC.value
    max_chiplets_per_ic: int = SimDefaults.DEF_MAX_CHIPLETS_PER_IC.value
    max_intermediary_sales: int = SimDefaults.DEF_MAX_INTERMEDIARY_SALES.value
    chiplet_cost: int = SimDefaults.DEF_CHIPLET_COST.value
    resale_markup: float = SimDefaults.DEF_RESALE_MARKUP.value
    ic_man_markup: float = SimDefaults.DEF_IC_MAN_MARKUP.value
    defect_prob: dict[Trust, float] = field(
        default_factory=lambda: SimDefaults.DEF_DEFECT_PROB.value
    )
    icm_find_defect_prob: float = SimDefaults.DEF_ICM_FIND_DEFECT_PROB.value
    num_chips_per_tx_min: int = SimDefaults.DEF_NUM_CHIPS_PER_TX_MIN.value
    num_chips_per_tx_max: int = SimDefaults.DEF_NUM_CHIPS_PER_TX_MAX.value


@dataclass
class SimMetadata:
    ctx: SimCtx
    randseed: bytes
    entities: set[Entity]


@dataclass
class IterTranscript:
    n_iter: int
    chiplet_prov: dict[int, list[tuple[Entity, float]]]
    chiplet_defective: dict[int, bool]
    chiplet_defect_found: dict[int, bool]
    ic_prov: list[tuple[Entity, float]] | None


class Simulation:
    def __init__(self,
                 name: str,
                 ctx: SimCtx,
                 logger: logging.Logger,
                 processed_dir: pathlib.Path,
                 randseed: bytes = None,
                 ):
        self.name = name
        self.ctx = ctx
        self.logger = logger
        self.processed_dir = processed_dir
        self.randseed = randseed

        self.iteration = 0
        self._init_rng()
        self._create_consortiums()
        self._init_entities()
        self._log_startup()

        self.write_data(
            SimMetadata(
                self.ctx,
                self.randseed,
                set(
                    self.chiplet_manufacturers+self.chiplet_distributors +
                    self.ic_manufacturers+self.ic_distributors+self.end_users
                )
            ),
            clean=True
        )

    def _init_rng(self):
        if not self.randseed:
            self.randseed = os.urandom(32)
        self.rng = random.Random(self.randseed)
        self.logger.info(f"RNG initialized with seed {repr(self.randseed)}")

    def _create_consortiums(self):
        self.consortiums = []
        self.consortiums.extend(
            [f"tc_{i}" for i in range(self.ctx.num_trusted_consortiums)]
        )
        self.consortiums.extend(
            [f"utc_{i}" for i in range(self.ctx.num_untrusted_consortiums)]
        )

    def _init_entities(self):
        def __init_entities(count: int, pfx: str, etype: EntityType, consortiums: list):
            elist = [
                Entity(
                    name=f"{pfx}_{i}",
                    entity_type=etype,
                    consortium=self.rng.choice(consortiums),
                ) for i in range(count)
            ]
            return elist

        self.chiplet_manufacturers = __init_entities(
            self.ctx.num_chiplet_man,
            'cm',
            EntityType.CHIPLET_MANUFACTURER,
            self.consortiums,
        )
        self.chiplet_distributors = __init_entities(
            self.ctx.num_chiplet_dist,
            'cd',
            EntityType.CHIPLET_DISTRIBUTOR,
            self.consortiums,
        )
        self.ic_manufacturers = __init_entities(
            self.ctx.num_ic_man,
            'icm',
            EntityType.IC_MANUFACTURER,
            self.consortiums,
        )
        self.ic_distributors = __init_entities(
            self.ctx.num_ic_dist,
            'icd',
            EntityType.IC_DISTRIBUTOR,
            self.consortiums,
        )
        self.end_users = __init_entities(
            self.ctx.num_end_users,
            'eu',
            EntityType.END_USER,
            self.consortiums[:1],  # End users always belong to TC0
        )

        self._cd_filt = {}
        for t in Trust:
            self._cd_filt[t] = list(filter(lambda e: e.trust == t,
                                           self.chiplet_distributors))

        self._icd_filt = {}
        for t in Trust:
            self._icd_filt[t] = list(filter(lambda e: e.trust == t,
                                            self.ic_distributors))

    def _log_startup(self):
        self.logger.info("Created simulation context")
        self.logger.debug(self.chiplet_manufacturers)
        self.logger.debug(self.chiplet_distributors)
        self.logger.debug(self.ic_manufacturers)
        self.logger.debug(self.ic_distributors)
        self.logger.debug(self.end_users)

    def write_data(self, obj, clean=False):
        mode = 'wb' if clean else 'ab'
        with open(self.processed_dir.joinpath(self.name), mode) as outfile:
            pickle.dump(obj, outfile)

    def _simulate_provenance(self,
                             start: Entity,
                             end: Entity,
                             cost: float,
                             intermed: list[Entity],
                             intermed_filtered: list[Entity]):
        assert not (
            start.trust == Trust.TRUSTED and end.trust == Trust.UNTRUSTED
        ), f"{end.name} cannot be untrusted when {start.name} is trusted"

        prov_path = [(start, cost)]
        n_intermed = self.rng.randrange(1, self.ctx.max_intermediary_sales)

        for _ in range(n_intermed):
            while True:
                if prov_path[-1][0].trust == end.trust:
                    # both T/U => intermediate nodes must be too
                    next_intermed = self.rng.choice(intermed_filtered)
                else:
                    next_intermed = self.rng.choice(intermed)

                if next_intermed == prov_path[-1][0]:  # Cannot sell to self
                    continue
                elif next_intermed == end:  # This should be the last entry
                    continue
                else:
                    prov_path.append(
                        (next_intermed,
                         round(self.ctx.resale_markup*prov_path[-1][1]))
                    )
                    break

        prov_path.append((end, 0))
        return prov_path

    def simulate_iteration(self):
        self.iteration += 1
        self.logger.info(f"Starting iteration {self.iteration}")

        # Chiplet lifecycle starts here
        icm = self.rng.choice(self.ic_manufacturers)
        self.logger.debug(f"IC manufacturer: {icm}")

        # Number of ICs in this "batch" of transactions
        n_ics = self.rng.randrange(
            self.ctx.num_chips_per_tx_min,
            self.ctx.num_chips_per_tx_max
        )
        self.logger.debug(f"n_ics: {n_ics}")

        # Number of chiplets per IC
        n_chiplets = self.rng.randrange(
            self.ctx.min_chiplets_per_ic,
            self.ctx.max_chiplets_per_ic
        )
        self.logger.debug(f"n_chiplets: {n_chiplets}")

        # Which CMs produced the chiplets used in this chip?
        if icm.trust == Trust.TRUSTED:
            cms = self.rng.choices(self.chiplet_manufacturers, k=n_chiplets)
        else:
            cms = self.rng.choices(
                [cm for cm in self.chiplet_manufacturers if cm.trust == Trust.UNTRUSTED],
                k=n_chiplets
            )
        self.logger.debug(f"chiplet manufacturers: {cms}")

        # Simulate the provenance from CMs to ICM
        chiplet_prov = {}
        for cnum in range(n_chiplets):
            chiplet_prov[cnum] = self._simulate_provenance(
                cms[cnum],
                icm,
                n_ics*self.ctx.chiplet_cost,
                self.chiplet_distributors,
                self._cd_filt[icm.trust]
            )
            self.logger.debug(
                f"chiplet {cnum} provenance: {chiplet_prov[cnum]}"
            )

        # Were any chiplets defective?
        can_proceed = True
        chiplet_defective: dict[int, bool] = {}
        chiplet_defect_found: dict[int, bool] = {}
        for cnum in range(n_chiplets):
            chiplet_defective[cnum] = \
                self.rng.random() < self.ctx.defect_prob[cms[cnum].trust]
            self.logger.debug(
                f"chiplet {cnum} defective={chiplet_defective[cnum]}"
            )
            if chiplet_defective[cnum]:
                if self.rng.random() < self.ctx.icm_find_defect_prob:
                    chiplet_defect_found[cnum] = True
                    self.logger.debug(f"ICM identified defect; penalizing")
                    can_proceed = False
                    continue
                else:
                    chiplet_defect_found[cnum] = False
                    self.logger.debug(
                        f"ICM could not identify the defect"
                    )

        # Simulate IC lifecycle if needed
        ic_prov = None
        if can_proceed:
            eu = self.rng.choice(self.end_users)
            self.logger.debug(f"End user: {eu}")

            ic_cost = round(
                self.ctx.ic_man_markup*sum(
                    map(
                        lambda prov: prov[-2][1],
                        chiplet_prov.values()
                    )
                )
            )
            ic_prov = self._simulate_provenance(
                icm, eu, ic_cost, self.ic_distributors, self._icd_filt[eu.trust]
            )
            self.logger.debug(f"ic provenance: {ic_prov}")
        else:
            self.logger.debug(
                "Defective chiplet(s) identified, skipping IC lifecycle"
            )

        self.write_data(
            IterTranscript(
                self.iteration,
                chiplet_prov,
                chiplet_defective,
                chiplet_defect_found,
                ic_prov
            )
        )


class SimData:
    def __init__(self, metadata: SimMetadata):
        self.metadata = metadata
        self.iter_transcripts: list[IterTranscript] = []


def load_sim_data(path: pathlib.Path):
    with open(path, 'rb') as f:
        try:
            metadata = pickle.load(f)
            assert type(metadata) == SimMetadata, "Corrupted sim data file"
            sim_data = SimData(metadata)
        except (EOFError, AssertionError):
            raise
        while True:
            try:
                iter_transcript = pickle.load(f)
                assert type(iter_transcript) == IterTranscript, \
                    "Corrupted sim data file"
                sim_data.iter_transcripts.append(iter_transcript)
            except AssertionError:
                raise
            except EOFError:
                break
    return sim_data


MD_PARAM_DEFAULT = 0.001
DISCOUNTING_PARAM_DEFAULT = {Trust.TRUSTED: 2, Trust.UNTRUSTED: 1}


class ReputationSimulator:
    def __init__(self,
                 sim_data: SimData,
                 md_param: float = MD_PARAM_DEFAULT,
                 discounting_param: dict[Trust, int] = DISCOUNTING_PARAM_DEFAULT):
        self.sim_data = sim_data
        self.md_param = md_param
        self.discounting_param = discounting_param
        self.reputations = {e: Reputation()
                            for e in self.sim_data.metadata.entities}
        self.calculate_reputation()

    def calculate_reputation(self):
        for iter_transcript in tqdm(self.sim_data.iter_transcripts):
            # Chiplet lifecycle
            for cnum, prov in iter_transcript.chiplet_prov.items():
                if cnum not in iter_transcript.chiplet_defect_found:
                    self.reward(iter_transcript.n_iter, prov)
                else:
                    self.penalize(iter_transcript.n_iter, prov)
            if not iter_transcript.ic_prov:
                continue
            # IC lifecycle
            if (len(list(filter(None, iter_transcript.chiplet_defective.values()))) ==
                    len(list(filter(None, iter_transcript.chiplet_defect_found.values())))):
                self.reward(iter_transcript.n_iter, iter_transcript.ic_prov)
            else:
                self.penalize(iter_transcript.n_iter, iter_transcript.ic_prov)

    def penalize(self, n_iter: int, prov: list[tuple[Entity, int]]):
        factor = self.md_param
        # Penalize everyone on the provenance path except the reporter
        for entity, ideal_reward_amount in prov[:-1]:
            self.reputations[entity].penalize(
                n_iter, factor, ideal_reward_amount
            )
            factor /= self.discounting_param[entity.trust]

    def reward(self, n_iter: int, prov: list[tuple[Entity, int]]):
        # Reward everyone on the provenance path except the reporter
        for entity, amount in prov[:-1]:
            self.reputations[entity].reward(n_iter, amount)
