"""Explicit spatial preparation with immutable previews and versioned publication."""

from dataclasses import dataclass, replace

import numpy as np
import scipy
from scipy.ndimage import affine_transform

from easyqmr.application.acquisitions import combine_acquisitions
from easyqmr.application.project import ObjectKind, ProjectObject
from easyqmr.core.acquisition import Acquisition, readonly, validate_affine
from easyqmr.core.t2 import ProcessingCancelled


def check_cancelled(cancelled):
    if cancelled and cancelled():
        raise ProcessingCancelled()


def spatial_image(acquisition, observation):
    """Convert RAS voxel geometry to SimpleITK's LPS physical coordinates."""
    import SimpleITK as sitk

    if not 0 <= observation < acquisition.observation_count:
        raise ValueError("Select an observation within the acquisition.")
    volume = acquisition.observations[..., observation]
    if not np.isfinite(volume).all():
        raise ValueError("Registration requires finite image intensities.")
    spacing = np.linalg.norm(acquisition.affine[:3, :3], axis=0)
    direction = acquisition.affine[:3, :3] / spacing
    if not np.allclose(direction.T @ direction, np.eye(3), rtol=0, atol=1e-5):
        raise ValueError(
            "Rigid registration requires an orthogonal voxel grid; the image is sheared."
        )
    lps = np.diag([-1.0, -1.0, 1.0])
    image = sitk.GetImageFromArray(np.asarray(volume.T, dtype=np.float32))
    image.SetSpacing(spacing.tolist())
    image.SetOrigin((lps @ acquisition.affine[:3, 3]).tolist())
    image.SetDirection((lps @ direction).ravel().tolist())
    return image


def rigid_transform(
    reference,
    moving,
    *,
    reference_observation=0,
    moving_observation=0,
    iterations=150,
    progress=None,
    cancelled=None,
):
    import SimpleITK as sitk

    if not 1 <= iterations <= 1000:
        raise ValueError("Registration iterations must be between 1 and 1000.")
    check_cancelled(cancelled)
    fixed = spatial_image(reference, reference_observation)
    source = spatial_image(moving, moving_observation)
    if min(reference.shape + moving.shape) < 8:
        raise ValueError(
            "Rigid registration requires at least eight voxels along each spatial axis."
        )
    for image in (fixed, source):
        values = sitk.GetArrayViewFromImage(image)
        if np.ptp(values) <= 0:
            raise ValueError("Rigid registration requires images with varying intensities.")
    fixed, source = (sitk.RescaleIntensity(image, 0, 1) for image in (fixed, source))
    initial = sitk.CenteredTransformInitializer(
        fixed, source, sitk.Euler3DTransform(), sitk.CenteredTransformInitializerFilter.GEOMETRY
    )
    registration = sitk.ImageRegistrationMethod()
    registration.SetNumberOfThreads(1)
    registration.SetMetricAsMattesMutualInformation(32)
    registration.SetMetricSamplingStrategy(registration.REGULAR)
    registration.SetMetricSamplingPercentage(0.25, 1729)
    registration.SetInterpolator(sitk.sitkLinear)
    registration.SetOptimizerAsRegularStepGradientDescent(1.0, 0.001, iterations)
    registration.SetOptimizerScalesFromPhysicalShift()
    registration.SetShrinkFactorsPerLevel([4, 2, 1])
    registration.SetSmoothingSigmasPerLevel([2, 1, 0])
    registration.SmoothingSigmasAreSpecifiedInPhysicalUnitsOn()
    registration.SetInitialTransform(initial, inPlace=False)

    def update():
        if cancelled and cancelled():
            registration.StopRegistration()
        if progress:
            progress(
                registration.GetCurrentLevel() * iterations + registration.GetOptimizerIteration(),
                iterations * 3,
            )

    registration.AddCommand(sitk.sitkIterationEvent, update)
    try:
        transform = registration.Execute(fixed, source)
    except RuntimeError as error:
        check_cancelled(cancelled)
        raise ValueError(f"Rigid registration failed: {error}") from error
    check_cancelled(cancelled)
    origin = np.array(transform.TransformPoint((0.0, 0.0, 0.0)))
    matrix = np.eye(4)
    matrix[:3, :3] = np.column_stack(
        [np.array(transform.TransformPoint(tuple(np.eye(3)[axis]))) - origin for axis in range(3)]
    )
    matrix[:3, 3] = origin
    lps = np.diag([-1.0, -1.0, 1.0, 1.0])
    return lps @ matrix @ lps, {
        "engine": "SimpleITK",
        "version": sitk.Version_VersionString(),
        "metric": "Mattes mutual information",
        "metric_value": registration.GetMetricValue(),
        "stop_condition": registration.GetOptimizerStopConditionDescription(),
        "iterations_per_level": iterations,
        "sampling_seed": 1729,
        "reference_observation": reference_observation,
        "moving_observation": moving_observation,
    }


def resample_acquisition(
    moving,
    reference,
    reference_to_source=None,
    *,
    interpolation="linear",
    provenance=None,
    cancelled=None,
):
    """Pull original intensities once onto the reference grid, retaining missing coverage as NaN."""
    if interpolation not in ("linear", "nearest"):
        raise ValueError("Select linear or nearest-neighbor interpolation.")
    transform = np.eye(4) if reference_to_source is None else validate_affine(reference_to_source)
    mapping = np.linalg.inv(moving.affine) @ transform @ reference.affine
    rounded = np.rint(mapping)
    mapping = np.where(np.isclose(mapping, rounded, rtol=0, atol=1e-12), rounded, mapping)
    data = np.empty((*reference.shape, moving.observation_count), dtype=np.float64)
    for observation in range(moving.observation_count):
        check_cancelled(cancelled)
        affine_transform(
            moving.observations[..., observation],
            mapping[:3, :3],
            offset=mapping[:3, 3],
            output_shape=reference.shape,
            output=data[..., observation],
            order=1 if interpolation == "linear" else 0,
            mode="constant",
            cval=np.nan,
            prefilter=False,
        )
    check_cancelled(cancelled)
    if not np.isfinite(data).any():
        raise ValueError("The images have no overlapping coverage on the reference grid.")
    step = {
        **(provenance or {}),
        "reference_to_source_ras": transform.tolist(),
        "reference_shape": list(reference.shape),
        "reference_affine": reference.affine.tolist(),
        "interpolation": interpolation,
        "resampling_engine": {"name": "SciPy", "version": scipy.__version__},
        "outside_coverage": "NaN",
    }
    metadata = {
        **moving.metadata,
        "ProcessingHistory": [
            *moving.metadata.get("ProcessingHistory", []),
            step,
        ],
    }
    data = data.reshape(*reference.shape, *moving.data.shape[3:])
    return Acquisition(
        readonly(data),
        reference.affine,
        dict(moving.parameters),
        metadata,
        moving.sources,
        "Prepared image",
    )


@dataclass(frozen=True)
class AlignmentPreview:
    reference: ProjectObject
    images: tuple[tuple[ProjectObject, Acquisition], ...]
    method: str


def prepare_alignment(
    project,
    reference_id,
    moving_ids,
    *,
    method="rigid",
    interpolation="linear",
    reference_observation=0,
    moving_observation=0,
    iterations=150,
    progress=None,
    cancelled=None,
):
    if method not in ("rigid", "resample"):
        raise ValueError("Select rigid registration or resampling only.")
    if not moving_ids or len(set(moving_ids)) != len(moving_ids) or reference_id in moving_ids:
        raise ValueError("Select a reference and one or more different moving images.")
    reference = project.get(reference_id, ObjectKind.DATASET)
    moving = [project.get(key, ObjectKind.DATASET) for key in moving_ids]
    images = []
    for index, node in enumerate(moving):
        check_cancelled(cancelled)
        transform, details = np.eye(4), {"engine": "SciPy"}
        if method == "rigid":
            transform, details = rigid_transform(
                reference.payload,
                node.payload,
                reference_observation=reference_observation,
                moving_observation=moving_observation,
                iterations=iterations,
                cancelled=cancelled,
                progress=(
                    lambda done, total, batch_index=index: progress(
                        batch_index * total + done, len(moving) * total
                    )
                )
                if progress
                else None,
            )
        result = resample_acquisition(
            node.payload,
            reference.payload,
            transform,
            interpolation=interpolation,
            cancelled=cancelled,
            provenance={
                **details,
                "operation": method,
                "reference_id": reference.id,
                "reference_revision": reference.revision,
                "source_id": node.id,
                "source_revision": node.revision,
            },
        )
        images.append((node, result))
        if progress:
            progress(index + 1, len(moving))
    check_cancelled(cancelled)
    return AlignmentPreview(reference, tuple(images), method)


def publish_alignment(project, preview, name, *, create_set=False):
    if not name.strip():
        raise ValueError("Enter an output name.")
    for node in (preview.reference, *(node for node, _ in preview.images)):
        if node.id not in project.objects or project.get(node.id).revision != node.revision:
            raise ValueError("The inputs changed. Run a new preparation preview before saving.")
    acquisitions = [preview.reference.payload, *(item for _, item in preview.images)]
    labels = [preview.reference.name, *(node.name for node, _ in preview.images)]
    combined = combine_acquisitions(acquisitions, labels) if create_set else None
    nodes = [
        project.add_dataset(
            acquisition,
            f"{name.strip()} · {node.name}",
            parent_ids=(node.id, preview.reference.id),
            operation=preview.method,
        )
        for node, acquisition in preview.images
    ]
    if combined is not None:
        parents = [preview.reference, *nodes]
        combined = replace(
            combined,
            metadata={
                **combined.metadata,
                "ProcessingHistory": [
                    {"operation": "prepared_image_set", "method": preview.method}
                ],
                "SourceDatasets": [{"id": node.id, "revision": node.revision} for node in parents],
            },
        )
        nodes.append(
            project.add_dataset(
                combined,
                name,
                parent_ids=[node.id for node in parents],
                operation="create prepared image set",
            )
        )
    return nodes
