# Finite-plate comparison for `sky130A`

Nominal technology `483e8c0a1db4af4792eea6c75c987ad2aa552a616e8668ffd5e30272959e9f89`

Review technology `f853286e42b8085d6b14fd6f585823c40dd210d27b0431b28e4d373c9dc5c41f`

Conductor `A` is the fixed `met1` plate. Conductor `B` is the moving `met2` plate. Both plates are 9 µm long. The common substrate is `subs`.

Values are in aF. The extractor uses `--scale y` and a side halo of `8 µm`. The budget extends the two-solver interval by 10 aF on each side. Changes from alignment must also match any sign shared by both references. Residuals are prediction minus reference, in `Palace` / Cartesian order.

## Width 1000 nm, displacement 540 nm

| Motion | Pair | Quantity | `Palace` | Cartesian | Nominal | Residuals | Check | Candidate | Residuals | Check |
|---|---|---|---:|---:|---:|---:|---|---:|---:|---|
| aligned | `A`–`B` | total | 1826.976 | 1820.707 | 1328.130 | -498.846 / -492.577 | miss | 1325.699 | -501.277 / -495.009 | miss |
| aligned | `A`–`subs` | total | 803.716 | 803.083 | 959.141 | +155.425 / +156.058 | miss | 959.141 | +155.425 / +156.058 | miss |
| aligned | `B`–`subs` | total | 604.188 | 604.625 | 658.520 | +54.332 / +53.895 | miss | 658.520 | +54.332 / +53.895 | miss |
| extended | `A`–`B` | total | 2005.298 | 1998.021 | 1609.194 | -396.104 / -388.826 | miss | 1606.548 | -398.750 / -391.473 | miss |
| extended | `A`–`B` | change | 178.322 | 177.313 | 281.064 | +102.742 / +103.751 | miss | 280.849 | +102.527 / +103.536 | miss |
| extended | `A`–`subs` | total | 724.868 | 723.779 | 959.141 | +234.273 / +235.362 | miss | 959.141 | +234.273 / +235.362 | miss |
| extended | `A`–`subs` | change | -78.848 | -79.304 | 0.000 | +78.848 / +79.304 | miss | 0.000 | +78.848 / +79.304 | miss |
| extended | `B`–`subs` | total | 800.935 | 802.662 | 783.650 | -17.285 / -19.012 | miss | 783.650 | -17.285 / -19.012 | miss |
| extended | `B`–`subs` | change | 196.747 | 198.038 | 125.130 | -71.617 / -72.908 | miss | 125.130 | -71.617 / -72.908 | miss |
| retracted | `A`–`B` | total | 1268.500 | 1261.434 | 951.769 | -316.731 / -309.666 | miss | 950.389 | -318.111 / -311.045 | miss |
| retracted | `A`–`B` | change | -558.476 | -559.273 | -376.361 | +182.114 / +182.912 | miss | -375.309 | +183.166 / +183.964 | miss |
| retracted | `A`–`subs` | total | 912.002 | 911.771 | 959.141 | +47.139 / +47.370 | miss | 959.141 | +47.139 / +47.370 | miss |
| retracted | `A`–`subs` | change | 108.286 | 108.688 | 0.000 | -108.286 / -108.688 | miss | 0.000 | -108.286 / -108.688 | miss |
| retracted | `B`–`subs` | total | 430.777 | 430.504 | 576.151 | +145.374 / +145.648 | miss | 576.151 | +145.374 / +145.648 | miss |
| retracted | `B`–`subs` | change | -173.411 | -174.121 | -82.369 | +91.042 / +91.752 | miss | -82.369 | +91.042 / +91.752 | miss |
| translated | `A`–`B` | total | 1458.314 | 1451.237 | 1232.833 | -225.481 / -218.404 | miss | 1231.238 | -227.076 / -219.999 | miss |
| translated | `A`–`B` | change | -368.662 | -369.470 | -95.297 | +273.365 / +274.173 | miss | -94.460 | +274.201 / +275.010 | miss |
| translated | `A`–`subs` | total | 826.286 | 825.685 | 959.141 | +132.855 / +133.456 | miss | 959.141 | +132.855 / +133.456 | miss |
| translated | `A`–`subs` | change | 22.570 | 22.602 | 0.000 | -22.570 / -22.602 | miss | 0.000 | -22.570 / -22.602 | miss |
| translated | `B`–`subs` | total | 641.102 | 641.954 | 701.281 | +60.179 / +59.327 | miss | 701.281 | +60.179 / +59.327 | miss |
| translated | `B`–`subs` | change | 36.915 | 37.330 | 42.761 | +5.847 / +5.432 | pass | 42.761 | +5.847 / +5.432 | pass |

## Width 3000 nm, displacement 200 nm

| Motion | Pair | Quantity | `Palace` | Cartesian | Nominal | Residuals | Check | Candidate | Residuals | Check |
|---|---|---|---:|---:|---:|---:|---|---:|---:|---|
| aligned | `A`–`B` | total | 4598.045 | 4595.663 | 3984.390 | -613.655 / -611.273 | miss | 3977.096 | -620.949 / -618.567 | miss |
| aligned | `A`–`subs` | total | 1358.101 | 1360.335 | 1572.315 | +214.214 / +211.980 | miss | 1572.315 | +214.214 / +211.980 | miss |
| aligned | `B`–`subs` | total | 825.773 | 830.312 | 790.224 | -35.549 / -40.088 | miss | 790.224 | -35.549 / -40.088 | miss |
| extended | `A`–`B` | total | 4697.010 | 4694.208 | 4132.717 | -564.293 / -561.491 | miss | 4125.207 | -571.802 / -569.001 | miss |
| extended | `A`–`B` | change | 98.965 | 98.545 | 148.327 | +49.362 / +49.782 | miss | 148.111 | +49.146 / +49.566 | miss |
| extended | `A`–`subs` | total | 1323.556 | 1325.604 | 1572.315 | +248.759 / +246.711 | miss | 1572.315 | +248.759 / +246.711 | miss |
| extended | `A`–`subs` | change | -34.546 | -34.731 | 0.000 | +34.546 / +34.731 | miss | 0.000 | +34.546 / +34.731 | miss |
| extended | `B`–`subs` | total | 892.789 | 897.852 | 836.568 | -56.220 / -61.283 | miss | 836.568 | -56.220 / -61.283 | miss |
| extended | `B`–`subs` | change | 67.016 | 67.539 | 46.344 | -20.671 / -21.195 | miss | 46.344 | -20.671 / -21.195 | miss |
| retracted | `A`–`B` | total | 4432.133 | 4429.728 | 3898.631 | -533.502 / -531.097 | miss | 3891.562 | -540.571 / -538.166 | miss |
| retracted | `A`–`B` | change | -165.912 | -165.935 | -85.759 | +80.153 / +80.176 | miss | -85.534 | +80.378 / +80.401 | miss |
| retracted | `A`–`subs` | total | 1395.923 | 1398.384 | 1572.315 | +176.392 / +173.931 | miss | 1572.315 | +176.392 / +173.931 | miss |
| retracted | `A`–`subs` | change | 37.822 | 38.048 | 0.000 | -37.822 / -38.048 | miss | 0.000 | -37.822 / -38.048 | miss |
| retracted | `B`–`subs` | total | 764.258 | 768.351 | 759.522 | -4.736 / -8.829 | pass | 759.522 | -4.736 / -8.829 | pass |
| retracted | `B`–`subs` | change | -61.515 | -61.961 | -30.702 | +30.814 / +31.259 | miss | -30.702 | +30.814 / +31.259 | miss |
| translated | `A`–`B` | total | 4532.841 | 4528.632 | 4046.958 | -485.884 / -481.674 | miss | 4039.673 | -493.168 / -488.959 | miss |
| translated | `A`–`B` | change | -65.203 | -67.031 | 62.568 | +127.771 / +129.599 | miss | 62.577 | +127.781 / +129.608 | miss |
| translated | `A`–`subs` | total | 1361.159 | 1363.477 | 1572.315 | +211.156 / +208.838 | miss | 1572.315 | +211.156 / +208.838 | miss |
| translated | `A`–`subs` | change | 3.058 | 3.142 | 0.000 | -3.058 / -3.142 | miss | 0.000 | -3.058 / -3.142 | miss |
| translated | `B`–`subs` | total | 831.711 | 836.226 | 805.867 | -25.845 / -30.359 | miss | 805.867 | -25.845 / -30.359 | miss |
| translated | `B`–`subs` | change | 5.938 | 5.914 | 15.643 | +9.705 / +9.729 | pass | 15.643 | +9.705 / +9.729 | pass |

## Width 6000 nm, displacement 540 nm

| Motion | Pair | Quantity | `Palace` | Cartesian | Nominal | Residuals | Check | Candidate | Residuals | Check |
|---|---|---|---:|---:|---:|---:|---|---:|---:|---|
| aligned | `A`–`B` | total | 8773.083 | 8737.584 | 7968.780 | -804.303 / -768.804 | miss | 7954.192 | -818.891 / -783.392 | miss |
| aligned | `A`–`subs` | total | 2189.201 | 2186.125 | 2492.076 | +302.875 / +305.951 | miss | 2492.076 | +302.875 / +305.951 | miss |
| aligned | `B`–`subs` | total | 1091.358 | 1093.084 | 987.780 | -103.578 / -105.304 | miss | 987.780 | -103.578 / -105.304 | miss |
| extended | `A`–`B` | total | 8940.373 | 8908.609 | 8249.844 | -690.529 / -658.765 | miss | 8235.041 | -705.332 / -673.568 | miss |
| extended | `A`–`B` | change | 167.289 | 171.025 | 281.064 | +113.775 / +110.039 | miss | 280.849 | +113.559 / +109.824 | miss |
| extended | `A`–`subs` | total | 2115.214 | 2113.014 | 2492.076 | +376.862 / +379.062 | miss | 2492.076 | +376.862 / +379.062 | miss |
| extended | `A`–`subs` | change | -73.987 | -73.111 | 0.000 | +73.987 / +73.111 | miss | 0.000 | +73.987 / +73.111 | miss |
| extended | `B`–`subs` | total | 1264.310 | 1265.161 | 1112.910 | -151.400 / -152.251 | miss | 1112.910 | -151.400 / -152.251 | miss |
| extended | `B`–`subs` | change | 172.952 | 172.077 | 125.130 | -47.822 / -46.947 | miss | 125.130 | -47.822 / -46.947 | miss |
| retracted | `A`–`B` | total | 8227.204 | 8198.256 | 7592.419 | -634.785 / -605.837 | miss | 7578.883 | -648.321 / -619.373 | miss |
| retracted | `A`–`B` | change | -545.880 | -539.328 | -376.361 | +169.518 / +162.967 | miss | -375.309 | +170.570 / +164.019 | miss |
| retracted | `A`–`subs` | total | 2281.108 | 2278.111 | 2492.076 | +210.968 / +213.965 | miss | 2492.076 | +210.968 / +213.965 | miss |
| retracted | `A`–`subs` | change | 91.907 | 91.986 | 0.000 | -91.907 / -91.986 | miss | 0.000 | -91.907 / -91.986 | miss |
| retracted | `B`–`subs` | total | 953.877 | 955.233 | 905.411 | -48.466 / -49.821 | miss | 905.411 | -48.466 / -49.821 | miss |
| retracted | `B`–`subs` | change | -137.481 | -137.851 | -82.369 | +55.112 / +55.483 | miss | -82.369 | +55.112 / +55.483 | miss |
| translated | `A`–`B` | total | 8389.582 | 8370.005 | 7873.483 | -516.099 / -496.522 | miss | 7859.732 | -529.851 / -510.273 | miss |
| translated | `A`–`B` | change | -383.501 | -367.579 | -95.297 | +288.204 / +272.282 | miss | -94.460 | +289.041 / +273.119 | miss |
| translated | `A`–`subs` | total | 2207.693 | 2204.627 | 2492.076 | +284.383 / +287.449 | miss | 2492.076 | +284.383 / +287.449 | miss |
| translated | `A`–`subs` | change | 18.492 | 18.502 | 0.000 | -18.492 / -18.502 | miss | 0.000 | -18.492 / -18.502 | miss |
| translated | `B`–`subs` | total | 1126.189 | 1127.987 | 1030.541 | -95.648 / -97.445 | miss | 1030.541 | -95.648 / -97.445 | miss |
| translated | `B`–`subs` | change | 34.831 | 34.903 | 42.761 | +7.930 / +7.859 | pass | 42.761 | +7.930 / +7.859 | pass |
