import numpy as np
import pytest

from easyqmr.core.spatial import acquisition_plane


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_plane_values_and_world_coordinates_match_original_volume(axis):
    values = np.arange(4 * 5 * 6).reshape(4, 5, 6)
    affine = np.array([[0, -2, 0.5, 10], [3, 0, 0.2, -15], [0, 0.3, 4, 20], [0, 0, 0, 1.0]])
    index = 1
    plane, transform = acquisition_plane(values, affine, axis, index)
    remaining = [value for value in range(3) if value != axis]
    for x, y in np.ndindex(plane.shape):
        voxel = [0, 0, 0]
        voxel[axis] = index
        voxel[remaining[0]], voxel[remaining[1]] = x, y
        assert plane[x, y] == values[tuple(voxel)]
        np.testing.assert_allclose(transform @ [x, y, 0, 1], affine @ [*voxel, 1])
