---
layout: page
title: "Optimal Speed Control of a Solar-Powered Robot Under Stochastic Solar Availability"
description: "How should a solar-powered robot adapt its speed when future sunlight is uncertain?"
img: assets/img/coursework/ners590/14-day-comparison.png
importance: 1
category: coursework
related_publications: false
---

**NERS 590 · Stochastic Differential Equations · University of Michigan · Independent Term Project**

A solar-powered robot has to balance progress now against the energy it may need later. Driving faster covers more distance, but can leave the battery vulnerable to a cloudy afternoon or several days of low sunlight.

In this project, I studied how a robot should adapt its speed to uncertain solar availability along a prescribed route. The clearest benefit appeared in a **14-day low-light study: stochastic planning increased mean survey distance by 49.34 km (5.56%)** over conditional mean-solar planning with a tuned battery reserve.

<p class="my-3">
  <a class="btn btn-sm btn-primary" href="https://github.com/kmgovind/ners-590-project" target="_blank" rel="noopener noreferrer">Code ↗</a>
  <a class="btn btn-sm btn-outline-primary" href="{{ '/assets/pdf/ners590-report.pdf' | relative_url }}" target="_blank" rel="noopener noreferrer">Project report (PDF)</a>
  <a class="btn btn-sm btn-outline-primary" href="{{ '/assets/pdf/ners590-presentation.pdf' | relative_url }}" target="_blank" rel="noopener noreferrer">Presentation (PDF)</a>
</p>

## My Contribution

I developed the stochastic solar and battery model, derived the Hamilton–Jacobi–Bellman (HJB) speed-control formulation, and implemented a unit-aware Julia simulator and finite-difference solver. I compared the resulting policies on shared, held-out weather realizations and checked whether small performance differences persisted under numerical refinement.

## How Much Is Stored Energy Worth?

For the 24-hour model, solar generation combines a clear-sky daily profile with a bounded, mean-reverting cloud-transmission process. The battery gains energy from sunlight and loses it to baseline loads and cubic propulsion power. Missions end at the deadline or battery depletion.

The HJB formulation maximizes expected remaining distance. Its central insight is that **speed depends on the marginal value of stored energy**: when another unit of battery energy is more valuable for future motion, the robot slows down. The policy uses the current time, charge, and cloud state; it does not see future weather samples.

I used the SeaTrac SP-48 as the reference platform, with an **11.7 kWh battery**, **750 W rated solar generation**, and a cubic propulsion model anchored to its motor rating and maximum speed. Charging efficiency and weather are modeling assumptions, rather than measurements from a deployment.

## 24 Hours: Feedback Helps, but the Baseline Matters

The first study compares stochastic feedback, mean-solar feedback, and a constant speed tuned separately for each scenario. Eight cases vary starting charge, cloud variance, and cloud persistence; each uses **100 shared evaluation paths**.

In the reference case:

| Policy               | Mean distance | Depleted runs |
| :------------------- | ------------: | ------------: |
| Stochastic feedback  |     159.42 km |       0 / 100 |
| Mean-solar feedback  |     159.43 km |       0 / 100 |
| Tuned constant speed |     155.52 km |       0 / 100 |

Stochastic feedback gains **3.90 km** over constant speed in this case, with a paired 95% interval of **[3.65, 4.14] km**. However, it does not outperform mean-solar feedback in the reference run.

<figure class="my-4">
  <img src="{{ '/assets/img/coursework/ners590/24-hour-comparison.svg' | relative_url }}" alt="Across eight 24-hour cases, stochastic feedback gains kilometers over tuned constant speed, while differences from mean-solar feedback are measured in meters and can be negative." class="img-fluid rounded" loading="lazy" data-zoomable style="width: 100%;">
  <figcaption class="caption text-center">The baseline changes the interpretation: gains over constant speed are in kilometers, while differences between the feedback policies are in meters. Error bars are paired, pointwise 95% intervals.</figcaption>
</figure>

An independent, finer-grid reference check gave a stochastic-minus-mean-solar difference of only **0.01 m**, with a 95% interval spanning zero. The largest main-grid gain over mean-solar feedback, **46.1 m**, occurs when low initial charge, greater cloud variability, and longer persistence are combined. This comparison does not isolate the effect of any one change.

## 14 Days: Planning for Prolonged Low Light

The second experiment is a separate daily decision model. A two-state Markov chain represents ordinary and low-light days, with synthetic low-light spells averaging four days. Each morning, both policies choose a daylight speed using the same battery and weather information, then remain stationary overnight.

<figure class="my-4">
  <img src="{{ '/assets/img/coursework/ners590/14-day-comparison.svg' | relative_url }}" alt="Over 100,000 shared 14-day weather paths, stochastic planning averages 936.95 kilometers versus 887.61 kilometers for conditional mean-solar planning with a tuned reserve, a gain of 49.34 kilometers or 5.56 percent." class="img-fluid rounded" loading="lazy" data-zoomable style="width: 100%;">
  <figcaption class="caption text-center">Both policies are tuned on separate training paths and evaluated on 100,000 shared weather paths. Neither has an observed battery depletion in this comparison.</figcaption>
</figure>

Stochastic planning travels **936.95 km**, compared with **887.61 km** for conditional mean-solar planning with a tuned reserve. The mean gain is **49.34 km**, with a paired 95% interval of **[48.88, 49.79] km**. Halving the energy and speed grid spacings retains the benefit, giving a **50.75 km** gain with no depletions for either policy.

## Takeaway and Scope

Accounting for uncertain sunlight is most useful in these experiments when the robot must rely on stored energy over extended low-light periods. Over a single day, mean-solar feedback already captures much of the benefit over constant speed.

These are simulation results using synthetic weather and finite-grid approximations, not field validation or a certified continuous optimal-control solution. The daily model aggregates harvest within each day and omits storm effects on propulsion. Zero observed depletions is an outcome of the evaluated models, not a general safety guarantee.

The [report]({{ '/assets/pdf/ners590-report.pdf' | relative_url }}) contains the derivations, numerical checks, and full results. The [repository](https://github.com/kmgovind/ners-590-project) includes the simulation and evaluation workflow.
