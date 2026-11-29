// Cube configuration file
module.exports = {
  // Enable SQL API and Dev Playground
  devServer: true,
  driverFactory: () => ({
    type: 'mssql',
    pool: {
      min: 0,
      max: 4,
      idleTimeoutMillis: 200,
      reapIntervalMillis: 100,
    },
  }),
};
