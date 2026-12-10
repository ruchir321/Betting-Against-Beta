# Betting Against Beta (BAFI 508)

Empirical replication and regime analysis of the Betting Against Beta (BAB) anomaly on U.S. equities from June 1930 through December 2023, built for BAFI 508 (Data Driven Investments) at UBC Sauder School of Business.

Project write-up and interactive charts: [ruchir321.github.io/projects/betting-against-beta/](https://ruchir321.github.io/projects/betting-against-beta/)

## Repository contents

- `BAFI508_Group7_BettingAgainstBeta.ipynb`: executed Jupyter notebook containing data preparation, rolling beta estimation, portfolio construction, CAPM and Fama-French 3-factor OLS regressions, and three market-regime cumulative return plots.
- `BAFI508_Group7_BettingAgainstBeta.html`: static HTML export of the executed notebook.
- `F-F_Research_Data_Factors.csv`: Ken French monthly market, size (SMB), value (HML), and risk-free rate (RF) factors (`1926-07` to `2024-01`, `1,171` monthly rows; `1,123` rows overlap the portfolio sample).
- `summary_tables.json`: machine-readable JSON export of the sample metadata, Cell 32 monthly moments, Table 1 excess-return moments, Table 2 CAPM OLS results, and Table 3 Fama-French 3-factor OLS results verified directly from the executed notebook outputs.

## Sample and methodology

1. **Beta estimation**: From monthly CRSP equity returns (`CRSP_Monthly.csv`), the notebook computes 60-month rolling correlations and rolling standard deviations for each stock (`permno`) against the CRSP value-weighted market return (`vwretd`), giving `beta = corr_60 * (sigma_stock_60 / sigma_mkt_60)`. Dropping initial burn-in rows leaves `2,981,527` valid stock-month observations spanning `1930-04` to `2023-12`.
2. **Portfolio construction**: Each month from `1930-06` to `2023-12` (`1,123` months), stocks with valid betas are sorted into five equal-weighted beta quintiles (`Portfolio_1_5` lowest beta through `Portfolio_5_5` highest beta) and two equal-weighted half-sample portfolios (`Portfolio_1_2` below-median beta, `Portfolio_2_2` above-median beta).
3. **BAB portfolio**: The notebook constructs `BettingAgainstBeta = 2 * Portfolio_1_2 - Portfolio_2_2`. Excess returns subtract `RF` from each portfolio (`bab - RF = 2 * (Portfolio_1_2 - RF) - (Portfolio_2_2 - RF)`).
4. **Performance evaluation**: Excess returns are evaluated via one-sample t-tests, monthly Sharpe ratios, CAPM time-series OLS regressions on `Mkt-RF`, and Fama-French 3-factor OLS regressions on `Mkt-RF`, `SMB`, and `HML`.
5. **Market-regime extension**: Cumulative growth of $1 invested is plotted across three subperiods: Bullish (`2011-01` to `2020-01`), Bearish/Volatile (`2000-01` to `2010-01`), and Flattish (`1970-01` to `1980-01`).

## Summary results (`1930-06` to `2023-12`, `N = 1,123` months)

All values below are monthly decimals unless noted (`R2` and `R2_adj` are in percent) and match the executed cells of `BAFI508_Group7_BettingAgainstBeta.ipynb` and `summary_tables.json`.

### Table 1: Monthly excess return moments (Cell 36)

| Metric | Portfolio_1_5 | Portfolio_2_5 | Portfolio_3_5 | Portfolio_4_5 | Portfolio_5_5 | BettingAgainstBeta |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mean | 0.007 | 0.009 | 0.010 | 0.011 | 0.014 | 0.005 |
| t-stat | 7.207 | 5.549 | 4.816 | 4.062 | 3.788 | 4.128 |
| p-value | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| SD | 0.034 | 0.053 | 0.068 | 0.087 | 0.125 | 0.039 |
| Skewness | 0.051 | 0.500 | 1.137 | 1.662 | 2.568 | -2.080 |
| Kurtosis | 9.774 | 11.098 | 13.329 | 16.726 | 21.902 | 18.784 |
| Sharpe Ratio (monthly) | 0.215 | 0.166 | 0.144 | 0.121 | 0.113 | 0.123 |

Monthly raw return means from Cell 32 are `0.010076` (`Portfolio_1_5`), `0.011393` (`Portfolio_2_5`), `0.012404` (`Portfolio_3_5`), `0.013197` (`Portfolio_4_5`), `0.016786` (`Portfolio_5_5`), and `0.007459` (`BettingAgainstBeta`), against mean `RF = 0.002663` and mean `Mkt-RF = 0.006527`.

### Table 2: CAPM OLS regressions (Cell 39)

| Metric | Portfolio_1_5 | Portfolio_2_5 | Portfolio_3_5 | Portfolio_4_5 | Portfolio_5_5 | BettingAgainstBeta |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Alpha | 0.004 | 0.003 | 0.002 | 0.001 | 0.001 | 0.006 |
| Alpha t-stat | 6.064 | 4.195 | 2.625 | 0.757 | 0.304 | 5.160 |
| Beta | 0.461 | 0.886 | 1.163 | 1.493 | 2.084 | -0.167 |
| Beta t-stat | 34.099 | 67.682 | 76.297 | 76.750 | 65.369 | -7.852 |
| R2 (%) | 50.914 | 80.340 | 83.853 | 84.012 | 79.218 | 5.213 |
| RMSE | 0.024 | 0.023 | 0.027 | 0.035 | 0.057 | 0.038 |

### Table 3: Fama-French 3-factor OLS regressions (Cell 42)

| Metric | Portfolio_1_5 | Portfolio_2_5 | Portfolio_3_5 | Portfolio_4_5 | Portfolio_5_5 | BettingAgainstBeta |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Alpha | 0.003567 | 0.001765 | 0.000589 | -0.001219 | -0.002256 | 0.005946 |
| Alpha t-stat / pval | 5.787 / 0.000 | 3.719 / 0.000 | 1.331 / 0.183 | -2.309 / 0.021 | -2.094 / 0.037 | 5.208 / 0.000 |
| Beta Mkt | 0.359581 | 0.749682 | 0.982599 | 1.256591 | 1.736668 | -0.151397 |
| Beta Mkt t-stat / pval | 28.998 / 0.000 | 78.501 / 0.000 | 110.360 / 0.000 | 118.289 / 0.000 | 80.123 / 0.000 | -6.590 / 0.000 |
| Beta SMB | 0.355033 | 0.444758 | 0.596430 | 0.797005 | 1.265019 | -0.085489 |
| Beta SMB t-stat / pval | 17.484 / 0.000 | 28.440 / 0.000 | 40.908 / 0.000 | 45.816 / 0.000 | 35.641 / 0.000 | -2.272 / 0.023 |
| Beta HML | 0.193515 | 0.296603 | 0.386435 | 0.486347 | 0.605752 | 0.009083 |
| Beta HML t-stat / pval | 11.085 / 0.000 | 22.061 / 0.000 | 30.829 / 0.000 | 32.519 / 0.000 | 19.851 / 0.000 | 0.281 / 0.779 |
| R2 (%) | 64.927333 | 91.108793 | 95.322735 | 95.950382 | 91.843797 | 5.650970 |
| R2_adj (%) | 64.833304 | 91.084956 | 95.310196 | 95.939526 | 91.821930 | 5.398024 |
| RMSE | 0.020405 | 0.015714 | 0.014651 | 0.017480 | 0.035666 | 0.037804 |

## Methodological caveats

- **Fixed 2:1 weighting and residual market beta**: Frazzini and Pedersen (2014) scale the low-beta and high-beta legs each month by `1 / beta_L` and `1 / beta_H` with rank weights so the portfolio has zero ex-ante market beta. This classroom implementation uses equal-weighted half-sample portfolios with fixed weights (`2 * Portfolio_1_2 - Portfolio_2_2`), which produces a statistically significant negative CAPM market beta of `-0.167` (`t = -7.852`) and FF3 market beta of `-0.151` (`t = -6.590`).
- **Equal-weighted small-cap tilt**: Equal weighting across all CRSP securities with valid 60-month betas tilts the quintile portfolios toward smaller firms, visible in the rising SMB loadings from `0.355` in `Portfolio_1_5` to `1.265` in `Portfolio_5_5`.
- **Negative skewness and tail risk**: The BAB return series exhibits skewness of `-2.080`, excess kurtosis of `18.784`, and a worst single-month return of `-41.67%` (`min = -0.416729` in Cell 32).
- **WRDS CRSP data licensing**: `CRSP_Monthly.csv` is licensed through Wharton Research Data Services (WRDS) and cannot be redistributed in this public repository. `F-F_Research_Data_Factors.csv` is included directly in the repository.

## Reproducing the notebook

1. Obtain monthly U.S. stock returns from WRDS CRSP (`PERMNO`, `date`, `SHRCD`, `EXCHCD`, `TICKER`, `FACPR`, `FACSHR`, `PRC`, `RET`, `SHROUT`, `vwretd`, `sprtrn`) covering at least 1925 through 2023 and save as `CRSP_Monthly.csv`.
2. Update the file paths in Cell 3 (`CRSP_Monthly.csv`) and Cell 26 (`F-F_Research_Data_Factors.csv`) to point to your local directory.
3. Run the notebook with Python 3.12+ using `uv`:

```bash
uv run --with pandas --with numpy --with scipy --with statsmodels --with matplotlib --with tqdm --with jupyter jupyter notebook BAFI508_Group7_BettingAgainstBeta.ipynb
```
