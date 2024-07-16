from __future__ import annotations
import argparse
import cProfile
import pstats
from dataclasses import dataclass, field
from enum import Enum
import random
from pprint import pprint
import logging
from datetime import datetime
import os
import pathlib
from tqdm import tqdm

thisdir = pathlib.Path(os.path.dirname(os.path.realpath(__file__)))


class Trust(Enum):
    TRUSTED = True
    UNTRUSTED = False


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
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self.zero_penalty_reputation = 0
        self.reputation = 0
        self.history = []

    def penalize(self, amount):
        self.reputation -= amount
        self.history.append(
            ('penalize', amount)
        )
        self.logger.debug(
            f"Penalized by amount {amount}; "
            f"new rep {self.reputation} normalized_rep {self.normalized_reputation}"
        )

    def reward(self, amount):
        self.reputation += amount
        self.zero_penalty_reputation += amount
        self.history.append(
            ('reward', amount)
        )
        self.logger.debug(
            f"Rewarded by amount {amount}; "
            f"new rep {self.reputation} normalized_rep {self.normalized_reputation}"
        )

    @property
    def normalized_reputation(self):
        return 0 if self.zero_penalty_reputation == 0 else (
            self.reputation/self.zero_penalty_reputation
        )


# Constants
NUM_CHIPLET_MAN = 100
NUM_CHIPLET_DIST = 10000
NUM_IC_MAN = 1000
NUM_IC_DIST = 2000
NUM_END_USERS = 1
NUM_TRUSTED_CONSORTIUMS = 2
NUM_UNTRUSTED_CONSORTIUMS = 2
NUM_ROUNDS = 100000
MIN_CHIPLETS_PER_IC = 2
MAX_CHIPLETS_PER_IC = 16
MAX_INTERMEDIARY_SALES = 3
CHIPLET_COST = 100
RESALE_MARKUP = 1.15
IC_MAN_MARKUP = 1.40
FAULTY_PROB = {
    Trust.TRUSTED: 0.001,
    Trust.UNTRUSTED: 0.005
}
DISCOUNTING_PARAM = {
    Trust.TRUSTED: 2,
    Trust.UNTRUSTED: 1
}
MD_PARAM = 0.5
ICM_FIND_FAULT_PROB = 0.85


class Simulation:
    def __init__(self, args: argparse.Namespace,
                 logger: logging.Logger, resultpath: pathlib.Path):
        self.args = args
        self.logger = logger
        self.resultpath = resultpath
        self.round = 0
        self.updated_this_round: list[Entity] = []
        self._init_rng()
        self._create_consortiums()
        self._init_entities()
        self._log_startup()

    def _init_rng(self):
        seed = os.urandom(32)
        self.rng = random.Random(seed)
        self.logger.info(f"RNG initialized with seed {repr(seed)}")

    def _create_consortiums(self):
        self.consortiums = []
        self.consortiums.extend(
            [f"tc_{i}" for i in range(NUM_TRUSTED_CONSORTIUMS)]
        )
        self.consortiums.extend(
            [f"utc_{i}" for i in range(NUM_UNTRUSTED_CONSORTIUMS)]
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
            for e in elist:
                self.reputations[e] = Reputation(logger=self.logger)
            return elist

        self.reputations: dict[Entity, Reputation] = {}
        self.chiplet_manufacturers = __init_entities(
            NUM_CHIPLET_MAN,
            'cm',
            EntityType.CHIPLET_MANUFACTURER,
            self.consortiums,
        )
        self.chiplet_distributors = __init_entities(
            NUM_CHIPLET_DIST,
            'cd',
            EntityType.CHIPLET_DISTRIBUTOR,
            self.consortiums,
        )
        self.ic_manufacturers = __init_entities(
            NUM_IC_MAN,
            'icm',
            EntityType.IC_MANUFACTURER,
            self.consortiums,
        )
        self.ic_distributors = __init_entities(
            NUM_IC_DIST,
            'icd',
            EntityType.IC_DISTRIBUTOR,
            self.consortiums,
        )
        self.end_users = __init_entities(
            NUM_END_USERS,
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

    def _dump_entities(self):
        for entity, reputation in self.reputations.items():
            self.logger.debug(
                f"entity: {entity}\n"
                f"reputation: {reputation.reputation}\n"
                f"history: {reputation.history}"
            )

    def _simulate_provenance(self, start: Entity, end: Entity, cost: float,
                             intermed: list[Entity],
                             intermed_filtered: list[Entity]):
        assert not (
            start.trust == Trust.TRUSTED and end.trust == Trust.UNTRUSTED
        ), f"{end.name} cannot be untrusted when {start.name} is trusted"
        prov_path = [(start, cost)]
        sell_to = None
        while True:
            if prov_path[-1][0].trust == end.trust:
                # both T/U => intermediate nodes must be too
                sell_to = self.rng.choice(intermed_filtered+[end])
            else:
                sell_to = self.rng.choice(intermed+[end])
            if sell_to == prov_path[-1][0]:  # Cannot buy from self
                continue
            if sell_to == end:
                # amount=0 as ICM/EU does not resell the chiplet/IC
                prov_path.append((end, 0))
                break
            prov_path.append(
                (sell_to, round(RESALE_MARKUP*prov_path[-1][1]))
            )
            if len(prov_path) > MAX_INTERMEDIARY_SALES+1:
                prov_path.append((end, 0))
                break
        return prov_path

    def penalize(self, prov: list[tuple[Entity, int]]):
        factor = MD_PARAM
        for entity, _ in prov[:-1]:  # Reporter does not get penalized
            amount = self.reputations[entity].reputation*factor
            self.logger.debug(f"Penalizing {entity.name}")
            self.reputations[entity].penalize(amount)
            self.updated_this_round.append(entity)
            factor /= DISCOUNTING_PARAM[entity.trust]

    def reward(self, prov: list[tuple[Entity, int]]):
        for entity, amount in prov[:-1]:  # Reporter does not get rewarded
            self.logger.debug(f"Rewarding {entity.name}")
            self.reputations[entity].reward(amount)
            self.updated_this_round.append(entity)

    def write_round_result(self):
        with open(self.resultpath, '+a') as outfile:
            for entity in self.updated_this_round:
                outfile.write(", ".join((
                    str(self.round),
                    entity.name,
                    entity.consortium,
                    str(self.reputations[entity].reputation),
                    str(self.reputations[entity].normalized_reputation))
                ))
                outfile.write('\n')
        self.updated_this_round = []

    def simulate_round(self):
        self.round += 1
        self.logger.info(f"Starting round {self.round}")

        # Chiplet lifecycle starts here
        icm = self.rng.choice(self.ic_manufacturers)
        self.logger.debug(f"IC manufacturer: {icm}")

        n_chiplets = self.rng.randrange(
            MIN_CHIPLETS_PER_IC, MAX_CHIPLETS_PER_IC)
        self.logger.debug(f"n_chiplets: {n_chiplets}")

        if icm.trust == Trust.TRUSTED:
            cms = self.rng.choices(self.chiplet_manufacturers, k=n_chiplets)
        else:
            cms = self.rng.choices(
                [cm for cm in self.chiplet_manufacturers if cm.trust == Trust.UNTRUSTED],
                k=n_chiplets
            )
        self.logger.debug(f"chiplet manufacturers: {cms}")

        chiplet_prov = {}
        for cnum in range(n_chiplets):
            chiplet_prov[cnum] = self._simulate_provenance(
                cms[cnum],
                icm,
                CHIPLET_COST,
                self.chiplet_distributors,
                self._cd_filt[icm.trust]
            )
            self.logger.debug(
                f"chiplet {cnum} provenance: {chiplet_prov[cnum]}"
            )

        # Were any chiplets faulty?
        can_proceed = True
        faulty: dict[int, bool] = {}
        for cnum in range(n_chiplets):
            faulty[cnum] = self.rng.random() < FAULTY_PROB[cms[cnum].trust]
            self.logger.debug(f"chiplet {cnum} faulty={faulty[cnum]}")
            if faulty[cnum]:
                if self.rng.random() < ICM_FIND_FAULT_PROB:
                    self.logger.debug(f"ICM identified fault; penalizing")
                    can_proceed = False
                    self.penalize(chiplet_prov[cnum])
                    continue
                else:
                    self.logger.debug(
                        f"ICM could not identify the fault; passing through to reward"
                    )
            self.reward(chiplet_prov[cnum])
        if not can_proceed:
            self.logger.debug(
                "Faulty chiplet(s) identified, skipping IC lifecycle"
            )
            self.write_round_result()
            return

        # IC lifecycle
        eu = self.rng.choice(self.end_users)
        self.logger.debug(f"End user: {eu}")

        ic_cost = round(
            IC_MAN_MARKUP*sum(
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

        # If we got here with zero faulty chiplets, reward
        # Else penalize entities in IC provenance AND chiplet provenance
        penalize = list(filter(lambda x: faulty[x] == True, faulty))
        if not penalize:
            self.logger.debug(
                "No faulty chiplets; rewarding IC provenance entities"
            )
            self.reward(ic_prov)
        else:
            self.logger.debug(
                "Faulty chiplets; penalizing entities in prov of IC & faulty chiplets"
            )
            self.penalize(ic_prov)
            for cnum in penalize:
                self.penalize(chiplet_prov[cnum])

        self.write_round_result()


def simulate(args: argparse.Namespace):
    # Set up logging
    curtime = datetime.strftime(datetime.now(), '%Y%m%d_%H%M%S')
    log_path = thisdir.joinpath("logs")
    log_path.mkdir(exist_ok=True)
    log_path = log_path.joinpath(f"simulation_{curtime}.log")
    print(f"Writing logs to {log_path}")
    logging.basicConfig(
        format='%(asctime)s %(levelname)s {%(module)s} [%(funcName)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        filename=str(log_path),
        encoding='utf-8',
        level=logging.INFO,
    )

    # Set up result path
    resultpath = thisdir.joinpath('results')
    resultpath.mkdir(exist_ok=True)
    resultpath = resultpath.joinpath(f"simulation_{curtime}.result")
    sim = Simulation(args, logging.getLogger(), resultpath)

    # Assumptions
    # 1. End users always belong to TC0 (since we are calculating trust from TC0's perspective)
    # 2. End users always purchase from ICDs belonging to TC0
    # 3. Sell possibilities: CM -> CD, CD -> CD|ICM, ICM -> ICD, ICD -> ICD|EU
    # 4. Txns can cross from untrusted consortium to trusted, but not vice versa
    # 5. Faults are only introduced at CM
    for _ in tqdm(range(NUM_ROUNDS)):
        sim.simulate_round()


def get_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()

    # Simulation parameters
    # parser.add_argument('-n', dest='num_sim_rounds',
    #                     default=NUM_SIM_ROUNDS_DEFAULT, type=int,
    #                     help="Number of rounds to run the simulation")
    # parser.add_argument('-o', dest='out_file',
    #                     default='sim', type=str,
    #                     help="Output filename")
    # parser.add_argument('-i', dest='is_interactive', action='store_const',
    #                     const=True, default=False,
    #                     help="Make the simulation interactive")

    return parser


if __name__ == "__main__":
    profile = cProfile.Profile()
    profile.enable()
    parser = get_parser()
    args = parser.parse_args()
    simulate(args)
    profile.disable()
    stats = pstats.Stats(profile).strip_dirs().sort_stats('cumtime')
    stats.print_stats(10)
