import numpy as np

from ase.data import covalent_radii

from iMolpro.vtk_molecule_widget import (ANGSTROM_TO_BOHR, BondActorCollection, GeometryActorCollection, bonded_pairs,
                                         HYDROGEN_PAIR_BOND_LIMIT)


def _atoms(*items):
    return [{'atomic_number': z, 'charge': z, 'xyz': tuple(float(c) * ANGSTROM_TO_BOHR for c in xyz)}
            for z, xyz in items]


def _reference_pairs(atoms):
    pairs = []
    for i, iatom in enumerate(atoms):
        for j, jatom in enumerate(atoms[:i]):
            distance = np.linalg.norm(np.array(iatom['xyz']) - np.array(jatom['xyz']))
            limit = (covalent_radii[iatom['atomic_number']] + covalent_radii[jatom['atomic_number']]) / 0.9
            if iatom['atomic_number'] == jatom['atomic_number'] == 1:
                limit = max(limit, HYDROGEN_PAIR_BOND_LIMIT)
            if distance / ANGSTROM_TO_BOHR < limit:
                pairs.append((i, j))
    return pairs


def test_bonded_pairs_agrees_with_pairwise_rule():
    rng = np.random.default_rng(1)
    atoms = _atoms(*[(int(z), rng.uniform(0, 4, 3)) for z in rng.choice([1, 6, 7, 8], 30)])
    assert sorted(bonded_pairs(atoms)) == sorted(_reference_pairs(atoms))
    assert bonded_pairs(atoms[:1]) == [] and bonded_pairs([]) == []


def test_bonds_form_and_break_when_reconnecting():
    # H-H-H: the second H is moved from bonded to the first atom to bonded to the third
    start = _atoms((1, (0, 0, 0)), (1, (0.6, 0, 0)), (1, (3.0, 0, 0)))
    end = _atoms((1, (0, 0, 0)), (1, (2.4, 0, 0)), (1, (3.0, 0, 0)))
    bonds = BondActorCollection(start)
    assert [(i, j) for i, j, _ in bonds.bonds] == [(1, 0)]
    first = bonds.bonds[0][2]

    new = bonds.update(end, reconnect=True)
    assert [(i, j) for i, j, _ in bonds.bonds] == [(2, 1)]
    assert len(new) == 1 and not first.GetVisibility() and bonds.bonds[0][2].GetVisibility()

    # Going back reuses the original actor and hides the new one
    assert bonds.update(start, reconnect=True) == []
    assert bonds.bonds[0][2] is first and first.GetVisibility()
    assert not bonds.actors[(2, 1)].GetVisibility()


def test_plain_update_keeps_connectivity():
    start = _atoms((1, (0, 0, 0)), (1, (0.6, 0, 0)))
    far = _atoms((1, (0, 0, 0)), (1, (5.0, 0, 0)))
    bonds = BondActorCollection(start)
    assert bonds.update(far) == []
    assert [(i, j) for i, j, _ in bonds.bonds] == [(1, 0)]  # a vibration frame doesn't change the bonds


def test_geometry_collection_returns_and_keeps_new_bond_actors():
    start = _atoms((1, (0, 0, 0)), (1, (3.0, 0, 0)))
    close = _atoms((1, (0, 0, 0)), (1, (0.6, 0, 0)))
    geometry = GeometryActorCollection(start)
    before = geometry.GetNumberOfItems()
    new = geometry.update(close, reconnect=True)
    assert len(new) == 1 and geometry.GetNumberOfItems() == before + 1


def test_update_geometry_adds_new_bond_actors_to_model_and_scene_only_when_reconnecting():
    from types import SimpleNamespace
    from iMolpro.vtk_molecule_widget import MoleculeWidget
    start = _atoms((1, (0, 0, 0)), (1, (3.0, 0, 0)))
    close = _atoms((1, (0, 0, 0)), (1, (0.6, 0, 0)))
    added_to_model, added_to_scene = [], []
    widget = SimpleNamespace(
        model=SimpleNamespace(geometry=GeometryActorCollection(start), AddItem=added_to_model.append),
        scene=SimpleNamespace(Add=added_to_scene.append,
                              GetRenderWindow=lambda: SimpleNamespace(GetInteractor=lambda: SimpleNamespace(Render=lambda: None))),
        nucleus_labels=SimpleNamespace(GetVisibility=lambda: False))
    MoleculeWidget.update_geometry(widget, close)  # as for a vibration: the bonds are left alone
    assert added_to_model == [] and added_to_scene == []
    MoleculeWidget.update_geometry(widget, close, reconnect=True)
    assert len(added_to_model) == 1 and added_to_scene == added_to_model


def test_equilibrium_h2_is_bonded_but_hydrogens_in_water_are_not():
    assert bonded_pairs(_atoms((1, (0, 0, 0)), (1, (0.74, 0, 0)))) == [(1, 0)]
    assert bonded_pairs(_atoms((1, (0, 0, 0)), (1, (1.1, 0, 0)))) == []
    water = _atoms((8, (0, 0, 0)), (1, (0.757, 0.586, 0)), (1, (-0.757, 0.586, 0)))  # H...H is 1.51 A
    assert sorted(bonded_pairs(water)) == [(1, 0), (2, 0)]
