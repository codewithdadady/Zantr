# Every number and what it means

All statistics describe **the trades the letters document well enough to measure**. A newsletter can leave trades out, and those
cannot be counted. So these figures are not his track record, and the site says so next to them.

General rules:

- Each number shows how many trades it rests on, opens the list of them, and says why the others are missing.
- Unknown is unknown. It is never zero, a win or a loss.
- Percent, R and dollars are never mixed. Position sizes are rarely known, so results are not weighted by size.
- Prices given as "around 45", and levels that are not stated fills, are left out unless you switch on approximate prices. A price given
  as a range gives a range, and the trade stays out of averages.
- Years group by purchase date, or by the first mention when the letters do not give the day of the purchase. You can switch to the sale or the first mention.

## One trade

| Number | Definition |
| --- | --- |
| Return | Long: (sale − purchase) ÷ purchase. Short: the reverse. With several purchases or sales, total money in and out, if all share counts are documented and add up. One partial sale with a stated fraction is weighted by it. Otherwise the return he states himself. Otherwise not calculated. Fees and dividends are not included. |
| Average purchase and sale price | Weighted by documented share counts. With several prices and no sizes: not calculated. |
| First risk | Distance from the purchase price to the **first** stop, in percent of the purchase price and per share. Stops moved later never change it. The first stop is the first one he publishes within ten days of the purchase, unless he says that he raised it or it already protects a gain. |
| R | Return ÷ first risk. For a position he added to: profit ÷ the risk of the first purchase. |
| Planned reward-to-risk | Distance to the target ÷ distance to the stop, if the target was published before the sale. A plan, not a result. |
| Result in dollars | From documented prices and share counts, or a total he states. One sale without a number of shares sells everything he had bought. After fees only if he states them. "$265 in gains" on one stock is a gain per share and not counted as money. |
| Days held | Calendar days from purchase to final sale, if both are known to the day. Trading days use the NYSE calendar. |
| Best and worst point | Highest and lowest daily price between the day after the purchase and the sale, from your price files, in percent and in R. Only if his purchase price fits that day's range within 1 %. Daily prices cannot show the order within a day. |
| After the sale | Change from his sale price to the last close within the next 60 trading days. |

A result within ±0.05 % is breakeven. If a calculated return and the one he states differ by more than 1.5 percentage points, the
trade is flagged. If a stock split between purchase and sale, the split must be recorded (`zantr action`), and the prices are then
restated and marked.

## Many trades

| Number | Definition |
| --- | --- |
| Win rate | Winners ÷ all closed trades with a known outcome. Breakevens are in the total. A second line shows it without them. |
| Average winner, average loser | Mean of the measured winners or losers, in percent, in R and in dollars separately. |
| Payoff ratio | Average winner ÷ size of the average loser, in the same unit. |
| Expectancy | Mean result of all closed, measured trades. Not a forecast. |
| Median | The middle result. |
| Profit factor | Sum of gains ÷ sum of losses. In percent or R it is built on unweighted results and is not a cash figure. |
| Largest winner, largest loser | Among closed, measured trades. |
| Reached 2R, 3R, 5R, 10R | Two separate counts: closed at that result, and touched it while open (needs price files). |
| Longest streaks | Longest observed run in order of sale date. Trades he did not publish could have broken it. |
| Concentration | Share of all gains that came from the largest, the 3 and 5 largest, and the top tenth of the winners. |
| Running result | Sum of results in order of sale. Not an account curve: sizes, overlaps and unpublished trades are unknown. |
| How often he … | Sold in parts, added, named a stop, was stopped out, kept a loss to 1R. Each with the number of trades it is measured against. |

**Groups.** A trade can have several setups or sectors, so it can appear in several rows. The page says so, and the total counts every trade
once. On each run the software checks that all ways of counting give the same number of trades, and stops with an error if they do not.

**Where a number comes from.** *Stated*: he gives it. *Calculated*: from documented prices. *Reconstructed*: from your price files.
*Mixed*: from more than one of these.

**What he claims about his results** ("up 34 % this year") is listed separately as his statement. It is never used in these numbers.
