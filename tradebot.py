from freqtrade.strategy import IStrategy
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import DecimalParameter, IntParameter

class ProStrategy(IStrategy):
    # تنظیمات کلی
    INTERFACE_VERSION = 3
    timeframe = '1h'  # تایم‌فریم ساعتی
    can_short = False  # فقط لانگ (خرید)

    # سود هدف (ROI)
    minimal_roi = {
        "0": 0.05,    # ۵% سود اولیه
        "30": 0.03,   # بعد از ۳۰ دقیقه، ۳%
        "60": 0.015   # بعد از ۶۰ دقیقه، ۱.۵%
    }

    # استاپ‌لاس و Trailing Stop
    stoploss = -0.08  # استاپ‌لاس اولیه ۸%
    trailing_stop = True
    trailing_stop_positive = 0.02  # سود ۲% قفل می‌شه
    trailing_stop_positive_offset = 0.025  # از ۲.۵% سود شروع به دنبال کردن

    # پارامترهای بهینه‌سازی
    buy_rsi = IntParameter(20, 40, default=30, space='buy')
    sell_rsi = IntParameter(60, 80, default=70, space='sell')
    volume_factor = DecimalParameter(1.0, 3.0, default=1.5, space='buy')
    atr_period = IntParameter(10, 20, default=14, space='buy')

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # اندیکاتورها
        dataframe['rsi'] = ta.RSI(dataframe, timeperiod=14)
        macd = ta.MACD(dataframe, fastperiod=12, slowperiod=26, signalperiod=9)
        dataframe['macd'] = macd[0]
        dataframe['macdsignal'] = macd[1]
        bollinger = ta.BBANDS(dataframe, timeperiod=20)
        dataframe['bb_lower'] = bollinger[0]
        dataframe['bb_middle'] = bollinger[1]
        dataframe['bb_upper'] = bollinger[2]
        dataframe['volume_mean'] = dataframe['volume'].rolling(window=20).mean()
        dataframe['atr'] = ta.ATR(dataframe, timeperiod=int(self.atr_period.value))
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # سیگنال خرید
        dataframe.loc[
            (dataframe['rsi'] < self.buy_rsi.value) &
            (dataframe['macd'] > dataframe['macdsignal']) &
            (dataframe['close'] <= dataframe['bb_lower']) &
            (dataframe['volume'] > dataframe['volume_mean'] * self.volume_factor.value),
            'enter_long'] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # سیگنال فروش
        dataframe.loc[
            (dataframe['rsi'] > self.sell_rsi.value) |
            (dataframe['macd'] < dataframe['macdsignal']),
            'exit_long'] = 1
        return dataframe

    def custom_stake_amount(self, pair: str, current_time, current_rate: float,
                           proposed_stake: float, min_stake: float, max_stake: float,
                           entry_tag: str, **kwargs) -> float:
        # تنظیم حجم پوزیشن بر اساس ATR
        dataframe, _ = self.dp.get_analyzed_dataframe(pair=pair, timeframe=self.timeframe)
        if dataframe is None or dataframe.empty:
            return proposed_stake
        atr = dataframe['atr'].iloc[-1]
        risk_per_trade = 0.01  # ریسک ۱% از بالانس
        stop_loss = abs(self.stoploss) * current_rate
        stake = (risk_per_trade * self.wallets.get_available_stake_amount()) / (atr * 2)
        return min(max(stake, min_stake), max_stake)

    def leverage(self, pair: str, current_time, current_rate: float,
                 proposed_leverage: float, max_leverage: float, side: str,
                 **kwargs) -> float:
        # اهرم ۱:۱ برای کاهش ریسک
        return 1.0